#!/usr/bin/env node

/**
 * 微信公众号文章搜索工具
 * 通过搜狗微信搜索获取微信公众号文章
 */

const https = require('https');
const zlib = require('zlib');

/**
 * 说明：本脚本不依赖任何第三方 npm 包（不再使用 cheerio），
 * 所有 HTML 解析均由下方内置的轻量解析函数完成，
 * 以保证在内网 / 离线环境下也能直接运行，无需 npm install。
 */

// ---------------------------------------------------------------------------
// 内置的零依赖 HTML 解析工具（替代 cheerio，仅覆盖本脚本所需的最小能力）
// ---------------------------------------------------------------------------

const NAMED_ENTITIES = {
  ldquo: '\u201c', rdquo: '\u201d', lsquo: '\u2018', rsquo: '\u2019',
  hellip: '\u2026', mdash: '\u2014', ndash: '\u2013', middot: '\u00b7',
};

/** 去除 HTML 标签并反转义常见实体，返回纯文本 */
function htmlToText(html) {
  if (!html) return '';
  return html
    .replace(/<script[\s\S]*?<\/script>/gi, '')
    .replace(/<style[\s\S]*?<\/style>/gi, '')
    .replace(/<[^>]+>/g, '')
    .replace(/&nbsp;/g, ' ')
    .replace(/&amp;/g, '&')
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
    .replace(/&quot;/g, '"')
    .replace(/&#39;/g, "'")
    .replace(/&(ldquo|rdquo|lsquo|rsquo|hellip|mdash|ndash|middot);/g, (_, n) => NAMED_ENTITIES[n])
    .replace(/&#(\d+);/g, (_, d) => String.fromCodePoint(Number(d)))
    .replace(/&#x([0-9a-fA-F]+);/g, (_, h) => String.fromCodePoint(parseInt(h, 16)))
    .replace(/\s+/g, ' ')
    .trim();
}

/**
 * 解码 URL 语境下的 HTML 实体。
 *
 * 搜狗结果页的 href 属性中，`&` 被写作 HTML 实体 `&amp;`（HTML 规范要求）。
 * 若原样输出/请求，该 URL 是**畸形**的：搜狗跳转页会把它当作无效参数，
 * 直接重定向到 `weixin.sogou.com/antispider/`（反爬页），
 * 导致 url_resolved 恒为 false、正文永远取不到（2026-11-05 实测：
 * 49 条检索结果中 24 条为未解析的中转链接，其中全部含未解码的 `&amp;`）。
 *
 * @param {string} u
 * @returns {string} 解码后的 URL
 */
function decodeUrlEntities(u) {
  if (!u) return '';
  return String(u)
    .replace(/&amp;/g, '&')
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
    .replace(/&quot;/g, '"')
    .replace(/&#39;/g, "'")
    .replace(/&nbsp;/g, ' ')
    .replace(/&#(\d+);/g, (_, d) => String.fromCodePoint(Number(d)))
    .replace(/&#x([0-9a-fA-F]+);/g, (_, h) => String.fromCodePoint(parseInt(h, 16)));
}

/**
 * 从一段 HTML 中提取指定标签的所有区块内容（支持同名标签嵌套）。
 * @param {string} html
 * @param {string} tag - 如 'li'
 * @returns {string[]} 每个匹配标签的内部 HTML
 */
function extractBlocks(html, tag) {
  const blocks = [];
  const openRe = new RegExp(`<${tag}\\b[^>]*>`, 'gi');
  const openTag = new RegExp(`<${tag}\\b[^>]*>`, 'i');
  const closeTag = new RegExp(`</${tag}>`, 'i');
  // ⚠️ 2026-11-16 性能修复：原实现每轮迭代都 html.slice(idx) 复制整个剩余串 → O(n²) 且大量分配。
  //   改为在原串上用「全局正则 + lastIndex 游标」做等价搜索（零拷贝），并加迭代守卫防理论死循环。
  //   语义等价性：rest.search(re) ≡ 从 idx 起在 html 中查找 re 的首个匹配位置。
  const openTagG = new RegExp(openTag.source, openTag.flags.indexOf('g') >= 0 ? openTag.flags : openTag.flags + 'g');
  const closeTagG = new RegExp(closeTag.source, closeTag.flags.indexOf('g') >= 0 ? closeTag.flags : closeTag.flags + 'g');
  let m;
  let guard = 0;
  const maxIter = html.length + 64;
  while ((m = openRe.exec(html)) !== null) {
    if (++guard > maxIter) { console.error('[解析] extractBlocks 迭代守卫触发，已中止（疑似异常 HTML）'); break; }
    let depth = 1;
    let idx = openRe.lastIndex;
    const start = idx;
    while (depth > 0 && idx < html.length) {
      openTagG.lastIndex = idx;
      const mo = openTagG.exec(html);
      const nextOpen = mo ? mo.index - idx : -1;
      closeTagG.lastIndex = idx;
      const mc = closeTagG.exec(html);
      const nextClose = mc ? mc.index - idx : -1;
      if (nextClose === -1) break;
      if (nextOpen !== -1 && nextOpen < nextClose) {
        depth++;
        idx += nextOpen + (mo ? mo[0].length : 0);
      } else {
        depth--;
        if (depth === 0) {
          blocks.push(html.slice(start, idx + nextClose));
          idx += nextClose + (mc ? mc[0].length : 0);
          openRe.lastIndex = idx;
          break;
        }
        idx += nextClose + (mc ? mc[0].length : 0);
      }
    }
  }
  return blocks;
}

/**
 * 提取带指定 class 的第一个元素的内部 HTML（用于 p.txt-info / .s-p / .s2 等）。
 * tag 传 '*' 时对任意标签名匹配（class 可能挂在 span 或 div 上）。
 */
function extractByClass(html, tag, className) {
  const tagPat = tag === '*' ? '[a-zA-Z][a-zA-Z0-9]*' : tag;
  const re = new RegExp(`<(${tagPat})\\b[^>]*class=["'][^"']*\\b${className}\\b[^"']*["'][^>]*>`, 'i');
  const m = re.exec(html);
  if (!m) return null;
  const matchedTag = m[1];
  // 简单闭合匹配（本页面结构层级浅，取到对应 close 标签）
  const blocks = extractBlocks(html.slice(m.index), matchedTag);
  return blocks.length > 0 ? blocks[0] : html.slice(m.index + m[0].length);
}

/** 提取 <a> 的 href 与文本（取第一个 a） */
function extractFirstAnchor(html) {
  const m = /<a\b[^>]*href=["']([^"']*)["'][^>]*>([\s\S]*?)<\/a>/i.exec(html);
  if (!m) return null;
  return { href: m[1], text: htmlToText(m[2]) };
}

/** 提取所有 <script> 标签内的文本 */
function extractScriptText(html) {
  let text = '';
  for (const m of html.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/gi)) {
    text += m[1] + '\n';
  }
  return text;
}

// 可配置 User-Agent 池（固定 20 个），每次请求随机选一个，避免固定 UA
const USER_AGENTS = [
  'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36',
  'Mozilla/5.0 (Macintosh; Intel Mac OS X 14_2_1) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.2 Safari/605.1.15',
  'Mozilla/5.0 (Macintosh; Intel Mac OS X 13_6_4) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36',
  'Mozilla/5.0 (Macintosh; Intel Mac OS X 14_3) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
  'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36',
  'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36',
  'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Edg/123.0.0.0 Chrome/123.0.0.0 Safari/537.36',
  'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Edg/122.0.0.0 Chrome/122.0.0.0 Safari/537.36',
  'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36',
  'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36',
  'Mozilla/5.0 (X11; Linux x86_64; rv:123.0) Gecko/20100101 Firefox/123.0',
  'Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:123.0) Gecko/20100101 Firefox/123.0',
  'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:123.0) Gecko/20100101 Firefox/123.0',
  'Mozilla/5.0 (iPhone; CPU iPhone OS 17_2 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.2 Mobile/15E148 Safari/604.1',
  'Mozilla/5.0 (iPhone; CPU iPhone OS 16_7 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.6 Mobile/15E148 Safari/604.1',
  'Mozilla/5.0 (iPad; CPU OS 17_2 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.2 Mobile/15E148 Safari/604.1',
  'Mozilla/5.0 (Linux; Android 14; Pixel 8 Pro) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Mobile Safari/537.36',
  'Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Mobile Safari/537.36',
  'Mozilla/5.0 (Linux; Android 14; SM-S918B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Mobile Safari/537.36',
  'Mozilla/5.0 (Linux; Android 13; Mi 11) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Mobile Safari/537.36',
];

function getRandomUserAgent() {
  return USER_AGENTS[Math.floor(Math.random() * USER_AGENTS.length)];
}

const HEADERS = {
  'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
  'Accept-Encoding': 'identity',
  'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
  'Host': 'weixin.sogou.com',
  'Referer': 'https://weixin.sogou.com/',
};

function sleep(ms) {
  return new Promise(resolve => setTimeout(resolve, ms));
}

function decompressBody(buffer, contentEncoding) {
  if (!contentEncoding) return buffer;
  const encoding = String(contentEncoding).toLowerCase();
  try {
    if (encoding.includes('gzip')) return zlib.gunzipSync(buffer);
    if (encoding.includes('deflate')) return zlib.inflateSync(buffer);
    if (encoding.includes('br')) return zlib.brotliDecompressSync(buffer);
  } catch (e) {
    // ⚠️ 2026-11-16 修复：原实现静默吞错 → 返回**未解压**的原始字节 → 下游 HTML 解析在乱码上跑
    //   → 产出空结果 → 空结果又会被 isAntiSpider 的兜底判据误报成「反爬拦截」
    //   （把「解压失败」伪装成「被限流」，排查方向被带偏）。现显式告警，暴露真实故障点。
    console.error(`[解压] ${encoding} 解压失败（${e && e.message ? e.message : e}）：已返回原始字节，下游解析结果不可信`);
  }
  return buffer;
}

/**
 * 统一的网络请求工具（仅 https），带超时与重试，可处理 gzip/deflate/br 解压。
 * @param {{
 *   url: string,
 *   method?: string,
 *   headers?: Object,
 *   timeoutMs?: number,
 *   retries?: number
 * }} options
 * @returns {Promise<{statusCode: number, headers: Object, body: Buffer}>}
 */
async function request(options) {
  const {
    url,
    method = 'GET',
    headers = {},
    timeoutMs = 15000,
    retries = 0,
  } = options;

  const lastErrorPrefix = `Request failed: ${method} ${url}`;

  for (let attempt = 0; attempt <= retries; attempt++) {
    try {
      const result = await new Promise((resolve, reject) => {
        const urlObj = new URL(url);
        const reqOptions = {
          hostname: urlObj.hostname,
          path: urlObj.pathname + urlObj.search,
          method,
          headers,
        };

        const req = https.request(reqOptions, (res) => {
          const chunks = [];
          res.on('data', (chunk) => chunks.push(chunk));
          res.on('end', () => {
            const raw = Buffer.concat(chunks);
            const body = decompressBody(raw, res.headers['content-encoding']);
            resolve({
              statusCode: res.statusCode || 0,
              headers: res.headers,
              body,
            });
          });
        });

        req.on('error', reject);
        req.setTimeout(timeoutMs, () => {
          req.destroy();
          reject(new Error('Request timeout'));
        });
        req.end();
      });

      return result;
    } catch (e) {
      if (attempt >= retries) {
        throw new Error(`${lastErrorPrefix}: ${e.message}`);
      }
      await sleep(300 + attempt * 300);
    }
  }

  throw new Error(`${lastErrorPrefix}: unexpected`);
}

async function requestText(options) {
  const resp = await request(options);
  return {
    ...resp,
    text: resp.body.toString('utf-8'),
  };
}

/**
 * 发起HTTP GET请求（返回状态码/响应头/正文，供入口探测使用）
 * ⚠️ 2026-12-31 修复：原 httpGet 只返回正文、丢弃 statusCode。搜狗旧入口
 *   （weixin.sogou.com/weixin）已改为 302（137 字节的 "302 Found" 页），
 *   不跟随重定向 → 正文极短 → isAntiSpider() 长度兜底判为反爬 → 误报「出口 IP 封锁」。
 *   现同时返回状态码与响应头，调用方可据此区分「入口已失效」与「反爬拦截」。
 * @param {string} url
 * @param {string} cookieStr
 * @returns {Promise<{statusCode: number, headers: Object, text: string}>}
 */
async function httpGetMeta(url, cookieStr = '') {
  const u = new URL(url);
  const headers = {
    ...HEADERS,
    'Host': u.hostname,
    'Referer': 'https://' + u.hostname + '/',
    'User-Agent': getRandomUserAgent(),
  };
  if (cookieStr) {
    headers['Cookie'] = cookieStr;
  }

  return requestText({
    url,
    headers,
    timeoutMs: 30000,
    retries: 1,
  });
}

/**
 * 发起HTTP GET请求
 * @param {string} url - 请求URL
 * @param {string} cookieStr - cookie字符串（可选）
 * @returns {Promise<string>} 响应HTML内容
 */
async function httpGet(url, cookieStr = '') {
  const resp = await httpGetMeta(url, cookieStr);
  return resp.text;
}

// ===== 新入口（www.sogou.com/iweixin）支持（2026-12-31 新增）=====
// 背景：weixin.sogou.com/weixin?type=2 已改为 302（入口下线），旧解析器拿不到任何结果；
// 搜狗现行微信垂类搜索入口为 www.sogou.com/iweixin?tab=weixin_vertical，服务端直出
// 50 条结果（Next.js 流式 SSR 的 <div hidden id="S:N"><article class="result-card">），
// 条目内直接给出 mp.weixin.qq.com 直链（含 src/timestamp/ver/signature），无需再走
// weixin.sogou.com/link 中转解析。
function buildIweixinUrl(query, page) {
  return 'https://www.sogou.com/iweixin?tab=weixin_vertical&query=' + encodeURIComponent(query) + '&page=' + page;
}

const IWEIXIN_PAGE_MARKERS = ['data-probe-list', 'result-card', 'pc-search-results'];
function isIweixinResultsPage(html) {
  if (!html) return false;
  return IWEIXIN_PAGE_MARKERS.some((m) => html.includes(m));
}

/** 解析新入口单条结果（<article class="result-card">…</article>） */
function parseIweixinArticle(articleHtml) {
  try {
    // 标题锚点：优先 data-log 标注 linkid=title 的 <a>，回退第一个指向 mp.weixin 且含文本的 <a>
    let title = '';
    let url = '';
    let mpAnchor = null;
    const openTagRe = /<a\b[^>]*>/gi;
    let m;
    while ((m = openTagRe.exec(articleHtml)) !== null) {
      const tag = m[0];
      const hm = /href=["']([^"']*)["']/i.exec(tag);
      if (!hm) continue;
      const href = decodeUrlEntities(hm[1]);
      if (!/mp\.weixin\.qq\.com/i.test(href)) continue;
      if (!mpAnchor) mpAnchor = { href, tagIndex: m.index, tagLen: tag.length };
      if (/linkid[^>]{0,40}title/i.test(tag)) {
        const after = articleHtml.slice(m.index + tag.length);
        const close = after.indexOf('</a>');
        const t = htmlToText(close >= 0 ? after.slice(0, close) : '');
        if (t) { title = t; url = href; break; }
      }
    }
    if (!title && mpAnchor) {
      const after = articleHtml.slice(mpAnchor.tagIndex + mpAnchor.tagLen);
      const close = after.indexOf('</a>');
      title = htmlToText(close >= 0 ? after.slice(0, close) : '');
      url = mpAnchor.href;
    }
    if (!title || !url) return null;

    // 摘要（p.text-yb-summary）
    let summary = '';
    const sumMatch = /<p\b[^>]*class=["'][^"']*text-yb-summary[^"']*["'][^>]*>([\s\S]*?)<\/p>/i.exec(articleHtml);
    if (sumMatch) summary = htmlToText(sumMatch[1]);

    // 来源与日期：两个 span.text-yb-caption（第一个=公众号名，最后=发布日期）
    const caps = [];
    const capRe = /<span\b[^>]*class=["'][^"']*text-yb-caption[^"']*["'][^>]*>([\s\S]*?)<\/span>/gi;
    let cm;
    while ((cm = capRe.exec(articleHtml)) !== null) {
      const t = htmlToText(cm[1]);
      if (t) caps.push(t);
    }
    const source = caps.length >= 1 ? caps[0] : '';
    const dateStr = caps.length >= 2 ? caps[caps.length - 1] : '';

    let datetime = '';
    let dateText = '';
    let timeDescription = '';
    const dm = /^(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})/.exec(dateStr);
    if (dm) {
      const y = dm[1];
      const mo = String(dm[2]).padStart(2, '0');
      const d = String(dm[3]).padStart(2, '0');
      datetime = `${y}-${mo}-${d} 00:00:00`;
      dateText = `${y}年${mo}月${d}日`;
      timeDescription = dateStr;
    }

    return {
      title,
      url: url.replace(/^http:\/\/mp\.weixin\.qq\.com/i, 'https://mp.weixin.qq.com'),
      summary,
      datetime,
      date_text: dateText,
      date_description: timeDescription || dateText,
      source,
    };
  } catch (error) {
    console.error('解析新入口文章失败:', error.message);
    return null;
  }
}

/** 从新入口页面 HTML 解析文章列表（50 条/页） */
function parseArticlesFromIweixinHtml(html, maxResults) {
  if (!html) return [];
  const articles = [];
  const re = /<article\b[^>]*class=["'][^"']*result-card[^"']*["'][^>]*>[\s\S]*?<\/article>/gi;
  let m;
  while ((m = re.exec(html)) !== null) {
    if (articles.length >= maxResults) break;
    const a = parseIweixinArticle(m[0]);
    if (a) articles.push(a);
  }
  return articles;
}

// 搜狗「合法空结果页」的判定标记：命中任一即认定是正常的「没搜到」页面，而非反爬拦截页。
// 该页面可能很短（实测样本 620 字符 / 1204 字节），必须先于长度判据豁免，
// 否则会被误判为 antispider，导致 searchWechatArticles 抛错，违反「合法空结果返回空列表」契约。
const LEGIT_EMPTY_MARKERS = [
  '没有找到相关的微信公众号文章',
  'no-result',
];

/**
 * 检测是否为搜狗反爬拦截页（antispider）。
 * 拦截页特征（按优先级）：
 *   1. body 含 'antispider' 关键字 —— 主判据，确定性最强；
 *   2. 页面短于阈值，且既无 ul.news-list、也无搜狗空结果页标记 —— 兜底判据。
 * 正常结果页含 ul.news-list；搜狗合法空结果页含 LEGIT_EMPTY_MARKERS 之一。
 * 注：长度阈值作用于「字符数」（JS 字符串长度），非字节数；合法空页样本实测 620 字符，
 *     故其合法性依赖标记豁免而非长度裕量。
 * @param {string} html
 * @returns {boolean}
 */
function isAntiSpider(html) {
  if (!html) return true;
  if (html.includes('antispider')) return true;
  if (html.includes('news-list')) return false;
  if (LEGIT_EMPTY_MARKERS.some((m) => html.includes(m))) return false;
  // ⚠️ 2026-11-16 修复：原兜底「长度<1000 即判反爬」会把**合法但稀疏**的结果页误判为拦截页
  //   （实测搜狗合法空结果页仅 620 字符；结果极少的关键词其页面同样可能不足 1000 字符）。
  //   现补「结构特征」判据：命中搜狗结果页/分页等稳定标记时判为正常页，仅在无任何特征时才走长度兜底。
  const SOFT_PAGE_MARKERS = ['news-box', 'news-list2', 'p-fy', 'mun', '下一页', '尾页', '搜狗微信', 'weixin.sogou.com'];
  if (SOFT_PAGE_MARKERS.some((m) => html.includes(m))) return false;
  return html.length < 1000;
}

/**
 * 从搜狗搜索页 HTML 中解析文章列表
 * @param {string} html
 * @param {number} maxResults
 */
function parseArticlesFromSearchHtml(html, maxResults) {
  const articles = [];

  // 定位 ul.news-list 区块
  const newsListHtml = extractByClass(html, 'ul', 'news-list');
  if (!newsListHtml) return [];

  const liBlocks = extractBlocks(newsListHtml, 'li');
  for (const liHtml of liBlocks) {
    if (articles.length >= maxResults) break;
    const article = parseArticle(liHtml);
    if (article) {
      articles.push(article);
    }
  }

  return articles;
}

/**
 * 从HTML中提取跳转URL（处理JavaScript跳转或meta refresh）
 * @param {string} html - HTML内容
 * @returns {string|null} 跳转URL
 */
function extractRedirectUrlFromHtml(html) {
  // 尝试匹配 meta refresh
  const metaMatch = html.match(/<meta[^>]*http-equiv=["']refresh["'][^>]*content=["']\d+;\s*url=([^"']+)["'][^>]*>/i);
  if (metaMatch) {
    return metaMatch[1];
  }
  
  // 尝试匹配 JavaScript 跳转
  const jsMatch = html.match(/location\.href\s*=\s*["']([^"']+)["']/i) || 
                  html.match(/location\s*=\s*["']([^"']+)["']/i) ||
                  html.match(/window\.location\s*=\s*["']([^"']+)["']/i);
  if (jsMatch) {
    return jsMatch[1];
  }

  // 尝试匹配“拼接 url 变量 + location.replace(url)”的跳转方式
  // 典型形态：
  //   var url = '';
  //   url += 'https://mp.';
  //   url += 'weixin.qq.com/...';
  //   window.location.replace(url)
  // 参考截图中的 Python 思路：re.findall("url\s*\+=\s*'([^']*)'") 后 join
  // 注意：单次遍历 + 引号类型交替捕获，保持片段在文档中的原始顺序；
  //       原先分两趟（先收全部单引号、再收全部双引号）会把双引号片段整体排到末尾，
  //       混合引号时拼出错误 URL，导致真实直链解析失败。
  const urlParts = [];
  for (const m of html.matchAll(/url\s*\+=\s*(?:'([^']*)'|"([^"]*)")/g)) {
    urlParts.push(m[1] !== undefined ? m[1] : m[2]);
  }
  if (urlParts.length > 0) {
    const joined = urlParts.join('');
    if (joined.includes('mp.weixin.qq.com')) {
      return joined;
    }
  }
  
  return null;
}

/**
 * 获取URL重定向后的真实地址（参考Python实现）
 * @param {string} url - 原始URL
 * @param {Object} cookieObj - cookie对象
 * @param {number} retries - 重试次数
 * @returns {Promise<string>} 重定向后的真实URL
 */
function getRealUrl(url, cookieStr = '', retries = 3) {
  return new Promise((resolve) => {
    // 解码 URL 实体（防御式）：调用方可能直接传入未解码的 href
    url = decodeUrlEntities(url);
    // 如果不是搜狗链接，直接返回原URL
    if (!url.includes('weixin.sogou.com')) {
      resolve(url);
      return;
    }

    (async () => {
      // 直接请求搜狗跳转页 /link?url=，不携带跨域 cookie（避免触发反爬）。
      // 搜狗跳转页通常 302 到 mp.weixin.qq.com/s?...，或返回含 JS 拼接真实地址的 HTML。
      const headers = {
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
        'Accept-Encoding': 'identity',
        'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
        'Host': 'weixin.sogou.com',
        'Referer': 'https://weixin.sogou.com/',
        'User-Agent': getRandomUserAgent(),
      };
      // 若提供浏览器 cookie（chrome-devtools 过码后提取），带上以规避直链请求的反爬
      if (cookieStr) {
        headers['Cookie'] = cookieStr;
      }

      for (let attempt = 0; attempt < retries; attempt++) {
        try {
          const resp = await request({
            url,
            headers,
            timeoutMs: 8000,
            retries: 0,
          });

          // 302 等重定向直接指向微信真实域名
          if (resp.statusCode >= 300 && resp.statusCode < 400 && resp.headers.location) {
            const redirectUrl = resp.headers.location;
            if (redirectUrl.includes('mp.weixin.qq.com')) {
              resolve(redirectUrl);
              return;
            }
            resolve(url);
            return;
          }

          if (resp.statusCode === 200) {
            const html = resp.body.toString('utf-8');
            // 跳转页自身也可能被反爬，识别后保留原 sogou 链接并标记失败
            if (html.includes('antispider')) {
              resolve(url);
              return;
            }
            const redirectUrl = extractRedirectUrlFromHtml(html);
            if (redirectUrl && redirectUrl.includes('mp.weixin.qq.com')) {
              resolve(redirectUrl);
              return;
            }
            resolve(url);
            return;
          }
          } catch (e) {
            // 记录直链解析异常以便排查（重试后仍失败则回退原 sogou 链接，保持优雅降级）
            console.error(`  [直链] 解析请求异常(第${attempt + 1}次): ${e && e.message ? e.message : e}`);
          }

        if (attempt < retries - 1) {
          await sleep(800);
        }
      }

      resolve(url);
    })();
  });
}

function parseCliArgs(args) {
  let query = '';
  let num = 10;
  let output = '';
  let resolveRealUrl = false;
  let days = 0; // 客户端按 datetime 二次过滤的时间窗（天），0 表示不过滤
  let cookieStr = ''; // 浏览器 Cookie：从 chrome-devtools（或浏览器手动）过验证码后提取的 cookie，用于绕过 antispider
  let fromHtml = ''; // 离线入口：读取本地搜狗结果页 HTML 直接解析，不发起任何网络请求

  // 非法输入一律显式抛错（由 main 统一转成 stderr 提示 + 退出码 2），
  // 不做静默降级——静默回落默认值会让「用户请求」与「实际行为」背离。
  const fail = (msg) => {
    throw new Error('参数错误：' + msg);
  };
  const readInt = (raw, name) => {
    if (raw === undefined) fail(`${name} 需要一个整数值（缺失）`);
    if (!/^-?\d+$/.test(String(raw).trim())) fail(`${name} 需要一个整数，收到：${raw}`);
    return Number.parseInt(raw, 10);
  };

  for (let i = 0; i < args.length; i++) {
    const a = args[i];
    if (a === '-n' || a === '--num') {
      const v = readInt(args[++i], a);
      if (v < 1) fail(`${a} 必须 ≥ 1（返回结果数量），收到：${v}`);
      if (v > 50) {
        console.error(`[提示] ${a} 上限为 50，已从 ${v} 截断为 50`);
        num = 50;
      } else {
        num = v;
      }
    } else if (a === '-o' || a === '--output') {
      const raw = args[++i];
      if (!raw) fail(`${a} 需要一个文件路径`);
      output = raw;
    } else if (a === '-d' || a === '--days') {
      const v = readInt(args[++i], a);
      if (v < 0) fail(`${a} 不能为负，收到：${v}`);
      days = v;
    } else if (a === '-r' || a === '--resolve-url') {
      resolveRealUrl = true;
    } else if (a === '-c' || a === '--cookie') {
      const raw = args[++i];
      if (raw === undefined) fail(`${a} 需要一个 Cookie 字符串`);
      cookieStr = raw;
    } else if (a === '--from-html') {
      // 离线解析入口：读取本地搜狗结果页 HTML，跳过全部网络请求
      const raw = args[++i];
      if (!raw) fail(`${a} 需要一个文件路径`);
      fromHtml = raw;
    } else if (a.startsWith('-')) {
      fail(`未知选项：${a}`);
    } else {
      if (query) fail(`仅接受一个关键词，收到多个：${query} / ${a}`);
      query = a;
    }
  }

  // --from-html 是纯离线解析入口；-r/--resolve-url 需要对每条中转链接发起网络请求做直链解析，
  // 二者语义冲突（离线入口约定不发起任何网络请求），按参数非法处理（main 统一转退出码 2）。
  if (fromHtml && resolveRealUrl) {
    fail('--from-html（离线解析）与 -r/--resolve-url（需网络解析直链）不能同时使用；离线入口不发起任何网络请求，请去掉 -r，或改走在线检索。');
  }

  return { query, num, output, resolveRealUrl, days, cookieStr, fromHtml };
}

/**
 * 解析「北京时间墙钟」字符串为绝对时刻（UTC 毫秒）。
 * datetime 字段统一为北京时间墙钟（UTC+8），故解析必须显式按 UTC+8 折算，
 * 不能依赖运行机本地时区——否则同一份数据在 UTC+8 与非 UTC+8 机器上会得到不同的时间窗判定。
 * @param {string} s - 'YYYY-MM-DD HH:mm:ss'
 * @returns {number} UTC 毫秒；格式非法返回 NaN
 */
function parseChinaDateTime(s) {
  if (!s) return NaN;
  const m = /^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2}):(\d{2})$/.exec(String(s).trim());
  if (!m) return NaN;
  // 北京时间 = UTC+8 → UTC 时刻 = 墙钟 - 8h（Date.UTC 会自动归一化负小时）
  return Date.UTC(+m[1], +m[2] - 1, +m[3], +m[4] - 8, +m[5], +m[6]);
}

/**
 * 按 datetime 字段做客户端二次时间过滤（服务端无可用时间筛选）。
 * @param {Array} articles
 * @param {number} days - 保留最近 N 天内、有可解析 datetime 的文章；0 表示不过滤
 * @returns {{kept: Array, dropped: number, undated: number}}
 */
function filterByDays(articles, days) {
  if (!days || days <= 0) return { kept: articles, dropped: 0, undated: 0 };
  const cutoff = Date.now() - days * 24 * 60 * 60 * 1000;
  const kept = [];
  let dropped = 0;
  let undated = 0;
  for (const a of articles) {
    if (!a.datetime) { undated++; continue; }
    const t = parseChinaDateTime(a.datetime);
    if (isNaN(t)) { undated++; continue; }
    if (t >= cutoff) kept.push(a); else dropped++;
  }
  return { kept, dropped, undated };
}

/**
 * 批量获取文章的真实URL
 * @param {Array} articles - 文章列表
 * @returns {Promise<Array>} 包含真实URL的文章列表
 */
async function resolveRealUrls(articles, cookieStr = '') {
  // 解析真实直链时不注入跨域 cookie：旧逻辑向 v.sogou.com 取 cookie 会触发 weixin 反爬；
  // 但若提供了浏览器 cookie（来自 chrome-devtools 过码），可一并传给 getRealUrl 以规避直链请求的反爬。

  console.error(`获取到 ${articles.length} 篇文章，开始解析真实URL...`);
  console.error('注意：搜狗微信有严格的反爬虫机制，可能无法获取真实URL');
  
  const results = [];
  let successCount = 0;
  let failCount = 0;
  
  for (let i = 0; i < articles.length; i++) {
    const article = articles[i];
    try {
      console.error(`[${i + 1}/${articles.length}] 解析: ${article.title.substring(0, 30)}...`);
      const realUrl = await getRealUrl(article.url, cookieStr);
      
      // 检查是否成功获取到真实URL（不是搜狗链接，也不是antispider页面）
      const isSuccess = !realUrl.includes('weixin.sogou.com') && !realUrl.includes('antispider');
      
      results.push({
        ...article,
        url: isSuccess ? realUrl : article.url,
        url_resolved: isSuccess
      });
      
      if (isSuccess) {
        successCount++;
      } else {
        failCount++;
      }
      
      // 添加延迟避免请求过快
      if (i < articles.length - 1) {
        await new Promise(resolve => setTimeout(resolve, 500 + Math.random() * 1000));
      }
    } catch (error) {
      console.error(`  解析失败: ${error.message}`);
      failCount++;
      results.push({
        ...article,
        url: article.url,
        url_resolved: false
      });
    }
  }
  
  console.error(`\n解析完成: 成功 ${successCount}, 失败 ${failCount}`);
  
  return results;
}

/**
 * 解析相对时间为绝对时间
 * @param {string} timeText - 时间文本（如"1天前"、"2小时前"、"30分钟前"）
 * @returns {Object} 包含datetime和dateText的对象
 */
function parseRelativeTime(timeText) {
  if (!timeText) return { datetime: '', dateText: '' };
  
  const now = new Date();
  let targetDate = new Date(now);
  
  // 匹配各种相对时间格式
  const dayMatch = timeText.match(/(\d+)天前/);
  const hourMatch = timeText.match(/(\d+)小时前/);
  const minuteMatch = timeText.match(/(\d+)分钟前/);
  const justNowMatch = timeText.match(/刚刚|just\s+now/i);

  if (dayMatch) {
    const days = parseInt(dayMatch[1]);
    targetDate.setDate(now.getDate() - days);
  } else if (hourMatch) {
    const hours = parseInt(hourMatch[1]);
    targetDate.setHours(now.getHours() - hours);
  } else if (minuteMatch) {
    const minutes = parseInt(minuteMatch[1]);
    targetDate.setMinutes(now.getMinutes() - minutes);
  } else if (justNowMatch) {
    // 「刚刚」= 当前时刻。此前落到默认分支返回空 datetime，
    // 会让该文章被 -d 时间窗计为 undated 而丢弃。
  } else {
    // 尝试匹配标准日期格式（如"2024-01-15"），按北京时间零点解释
    const dateMatch = timeText.match(/(\d{4})-(\d{2})-(\d{2})/);
    if (dateMatch) {
      targetDate = new Date(Date.UTC(
        parseInt(dateMatch[1]), parseInt(dateMatch[2]) - 1, parseInt(dateMatch[3]), 0, 0, 0
      ) - 8 * 60 * 60 * 1000);
    } else {
      return { datetime: '', dateText: timeText };
    }
  }

  // 与时间戳分支保持同一时区口径：统一输出北京时间（UTC+8）墙钟，
  // 避免同一字段混用 UTC 与 UTC+8 两种表示（此前相差 8 小时）。
  const datetime = formatChinaDateTime(targetDate);
  const cn = new Date(targetDate.getTime() + 8 * 60 * 60 * 1000);
  const dateText = `${cn.getUTCFullYear()}年${String(cn.getUTCMonth() + 1).padStart(2, '0')}月${String(cn.getUTCDate()).padStart(2, '0')}日`;

  return { datetime, dateText };
}

/**
 * 将Date对象格式化为中国时区（UTC+8）的datetime字符串
 * @param {Date} date - Date对象
 * @returns {string} YYYY-MM-DD HH:mm:ss 格式的中国时间
 */
function formatChinaDateTime(date) {
  // 转换为中国时间（UTC+8）
  const chinaTime = new Date(date.getTime() + 8 * 60 * 60 * 1000);
  const year = chinaTime.getUTCFullYear();
  const month = String(chinaTime.getUTCMonth() + 1).padStart(2, '0');
  const day = String(chinaTime.getUTCDate()).padStart(2, '0');
  const hours = String(chinaTime.getUTCHours()).padStart(2, '0');
  const minutes = String(chinaTime.getUTCMinutes()).padStart(2, '0');
  const seconds = String(chinaTime.getUTCSeconds()).padStart(2, '0');
  return `${year}-${month}-${day} ${hours}:${minutes}:${seconds}`;
}

/**
 * 解析单篇文章
 * @param {string} liHtml - 单个 <li> 的内部 HTML
 * @returns {Object|null} 文章数据对象
 */
function parseArticle(liHtml) {
  try {
    // 获取标题和URL（h3 内的第一个 a）
    const h3Html = extractBlocks(liHtml, 'h3')[0] || '';
    const titleAnchor = extractFirstAnchor(h3Html || liHtml);
    if (!titleAnchor || !titleAnchor.text) return null;

    const title = titleAnchor.text;
    // ★ 解码 URL 实体：href 属性中的 `&amp;` 必须还原为 `&`，否则 URL 畸形、
    //   搜狗跳转页会重定向到 antispider 页（2026-11-05 实测修正）
    let url = decodeUrlEntities(titleAnchor.href || '');

    // 处理相对URL
    if (url.startsWith('/')) {
      url = `https://weixin.sogou.com${url}`;
    }

    // 获取概要（p.txt-info）
    const txtInfoHtml = extractByClass(liHtml, 'p', 'txt-info');
    const summary = txtInfoHtml ? htmlToText(txtInfoHtml) : '';

    // 获取日期和来源
    let datetime = '';
    let dateText = '';
    let source = '';
    let timeDescription = ''; // 原始时间文字描述（如"2小时前"）

    const sourceBoxHtml = extractByClass(liHtml, '*', 's-p');
    if (sourceBoxHtml) {
      // 找不到 .s2 时不取时间（计入 undated），避免从无关 script 误取数字
      const s2Html = extractByClass(sourceBoxHtml, '*', 's2') || '';
      const scriptText = extractScriptText(s2Html);
      const timestampMatch = scriptText.match(/(\d{10})/);

      if (timestampMatch) {
        const timestamp = parseInt(timestampMatch[1]) * 1000;
        const date = new Date(timestamp);
        datetime = formatChinaDateTime(date);
        // ⚠️ 2026-11-16 修复：原用 date.getFullYear()/getMonth()/getDate()（**本地时区** getter），
        //   而 datetime 用 formatChinaDateTime（UTC+8 墙钟）→ 非 UTC+8 机器上二者日期可能相差一天。
        //   统一改为 UTC+8 口径（与 datetime 严格对齐）。
        const cn8 = new Date(timestamp + 8 * 60 * 60 * 1000);
        dateText = `${cn8.getUTCFullYear()}年${String(cn8.getUTCMonth() + 1).padStart(2, '0')}月${String(cn8.getUTCDate()).padStart(2, '0')}日`;

        // 计算相对时间描述
        const now = new Date();
        const diffMs = now - date;
        const diffHours = Math.floor(diffMs / (1000 * 60 * 60));
        const diffDays = Math.floor(diffMs / (1000 * 60 * 60 * 24));
        if (diffDays > 0) {
          timeDescription = `${diffDays}天前`;
        } else if (diffHours > 0) {
          timeDescription = `${diffHours}小时前`;
        } else {
          const diffMinutes = Math.floor(diffMs / (1000 * 60));
          timeDescription = diffMinutes > 0 ? `${diffMinutes}分钟前` : '刚刚';
        }
      } else {
        // 无时间戳，尝试从纯文本获取
        const timeText = htmlToText(s2Html);
        if (timeText) {
          timeDescription = timeText;
          const parsedTime = parseRelativeTime(timeText);
          datetime = parsedTime.datetime;
          dateText = parsedTime.dateText;
        }
      }

      // 获取来源公众号名称 - 优先 .all-time-y2，其次 a.account
      const sourceSpanHtml = extractByClass(sourceBoxHtml, '*', 'all-time-y2');
      if (sourceSpanHtml) {
        source = htmlToText(sourceSpanHtml);
      } else {
        const accountRe = /<a\b[^>]*class=["'][^"']*\baccount\b[^"']*["'][^>]*>([\s\S]*?)<\/a>/i;
        const am = accountRe.exec(sourceBoxHtml);
        if (am) source = htmlToText(am[1]);
      }
    }

    return {
      title,
      url,
      summary,
      datetime,
      date_text: dateText,
      date_description: timeDescription || dateText,
      source
    };
  } catch (error) {
    console.error('解析文章失败:', error.message);
    return null;
  }
}

/**
 * 搜索微信公众号文章
 * @param {string} query - 搜索关键词
 * @param {number} maxResults - 最大返回结果数（默认10，最大50）
 * @returns {Promise<Array>} 文章列表
 */
async function searchWechatArticles(query, maxResults = 10, resolveRealUrl = false, days = 0, cookieStr = '') {
  // 限制最大结果数
  maxResults = Math.min(maxResults, 50);

  // 若启用时间窗过滤，多抓几页以补足过滤后的数量（上限 50）
  const targetRaw = days > 0 ? Math.min(maxResults * 3, 50) : maxResults;

  const articles = [];
  let page = 1;
  let lastError = null; // 记录首个非反爬的请求失败，用于区分「请求失败」与「确实没搜到」
  const pagesNeeded = Math.ceil(targetRaw / 10);

  // 入口选择状态：null=未定、'iweixin'=新入口（首选）、'legacy'=旧入口（已 302 失效的兼容回退）
  let entry = null;

  while (articles.length < targetRaw && page <= pagesNeeded) {
    try {
      let parsed = [];

      // 方案 A（首选，2026-12-31 修复）：新入口 www.sogou.com/iweixin?tab=weixin_vertical。
      //   旧入口 weixin.sogou.com/weixin?type=2 已 302（137 字节 "302 Found" 页）→ 正文极短 →
      //   被 isAntiSpider 的长度兜底误判成「反爬 / 出口 IP 封锁」，导致全量误诊连锁。
      //   新入口 200 + Next.js 流式 SSR（<article class="result-card">）直出 50 条，且条目内即为
      //   mp.weixin.qq.com 直链（无需再走 weixin.sogou.com/link 中转解析）。
      if (entry !== 'legacy') {
        // 新入口偶发瞬时 302/限流（实测 2026-12-31：首次调用失败、复跑成功）；
        // 先做 2 次短退避重试，仍不可用才判定新入口失效并回退旧入口。
        for (let attempt = 0; attempt < 3; attempt++) {
          try {
            const newResp = await httpGetMeta(buildIweixinUrl(query, page), cookieStr);
            if (newResp.statusCode === 200 && isIweixinResultsPage(newResp.text)) {
              entry = 'iweixin';
              parsed = parseArticlesFromIweixinHtml(newResp.text, targetRaw - articles.length);
              break;
            }
            if (attempt < 2) { await sleep(800 + attempt * 800); continue; }
            if (entry === null) entry = 'legacy';
            console.error(`[入口] 新入口不可用（HTTP ${newResp.statusCode}），回退旧入口`);
          } catch (newErr) {
            if (attempt < 2) { await sleep(800 + attempt * 800); continue; }
            if (entry === 'iweixin') throw newErr;
            if (entry === null) entry = 'legacy';
          }
        }
      }

      // 方案 B（兼容旧入口）：仅在新入口不可用（非 200 或无结果页特征）时启用，保留旧契约与回归用例
      if (entry === 'legacy') {
        const encodedQuery = encodeURIComponent(query);
        const url = `https://weixin.sogou.com/weixin?query=${encodedQuery}&s_from=input&_sug_=n&type=2&page=${page}&ie=utf8`;

        // 请求搜索页：默认不带跨域 cookie（避免触发反爬）；若提供浏览器 cookie（来自 chrome-devtools
        // 过验证码后提取的登录态），则带上以绕过 antispider（浏览器驱动降级路径）。
        const html = await httpGet(url, cookieStr);

        // 反爬护栏：命中 antispider 拦截页时明确抛出，避免静默返回 total=0 误导用户
        if (isAntiSpider(html)) {
          if (!cookieStr) {
            // ⚠️ 2026-11-16 修复（建议 1 · 文案事实错误 + 事实核验）：
            //   原文案硬编码了「验证页：https://weixin.sogou.com/weixin?type=2&query=<词>」并要求
            //   「打开验证页过码」。但该 URL **就是搜索结果页本身**，搜狗的真实验证码页是
            //   weixin.sogou.com/antispider/（不可直接导航）。实测打开该 URL 得到
            //   hasAntispider=false / hasNewsList=true / liCount=10 的**正常搜索结果页**，
            //   物理上不存在验证码 —— 按旧文案行事会向用户下达一个前提为假的指令。
            //   现改为：① 明确拦截页的真实形态；② 把「零人工取凭据」列为首选；
            //   ③ 人工过码降级为「确系验证码页出现时」的兜底分支。
            throw new Error('ANTI_SPIDER: 搜狗微信触发反爬拦截（antispider），本次请求被拦截，无法获取文章列表。\n' +
              '⚠️ 拦截页是 weixin.sogou.com/antispider/（**不可直接导航**，无法靠「打开某个页面过码」解决）。\n' +
              '处置顺序（由轻到重，先走零人工路径）：\n' +
              '  1) 稍后重试（会话维风控通常随时间解除；IP 维锁封不会）；\n' +
              '  2) 零人工取凭据：经 chrome-devtools 的 localization/start.cjs 拉起真实调试浏览器（可见窗口、带调试端口），\n' +
              '     先访问 https://www.sogou.com/ 主域种下会话标识，再访问 https://weixin.sogou.com/ 搜索页，\n' +
              '     然后运行 node "<wechat-article-search 技能目录>/scripts/get_sogou_cookie.js" 取回 Cookie\n' +
              '     （须 SNUID / SUID / SUV 三键齐全，退出码 0 才可用），以 -c "<cookie>" 重试；\n' +
              '  3) 仅当上述仍失败、且浏览器中**确实出现**验证码页需要人工点选时，才请用户手动完成人机验证后重取 Cookie；\n' +
              '  4) 更换网络出口 IP（IP 维锁封的唯一解法，Cookie 方案无法覆盖）。');
          }
          throw new Error('ANTI_SPIDER: 即便携带浏览器 cookie 仍被拦截 —— cookie 可能已失效或不完整（缺 SNUID/SUID/SUV 任一即视为残缺）。\n' +
            '请按零人工路径重新取完整三键 Cookie：先访问 https://www.sogou.com/ 主域，再访问微信搜索页，\n' +
            '然后运行 node scripts/get_sogou_cookie.js（退出码 0 = 三键齐全，退出码 3 = 残缺）。若确系 IP 维锁封，只能更换网络出口 IP。');
        }

        parsed = parseArticlesFromSearchHtml(html, targetRaw - articles.length);
      }

      if (parsed.length === 0) break;
      articles.push(...parsed);

      page++;

      // 请求间隔（固化的反爬节流，避免连续请求触发限流）
      if (page <= pagesNeeded) {
        await new Promise(resolve => setTimeout(resolve, 1200 + Math.random() * 1200));
      }
    } catch (error) {
      // 反爬拦截是不可重试的硬错误，向上抛出以在 main 中给出明确提示；其余错误按原逻辑降级
      if (error && error.message && error.message.startsWith('ANTI_SPIDER')) throw error;
      console.error(`请求第${page}页失败:`, error.message);
      if (!lastError) lastError = error;
      break;
    }
  }

  // 首页即失败且一篇都没取到：这是「请求失败」（网络/服务端/连接重置），
  // 不是「确实没搜到」。必须显式抛错，让调用方以退出码 1 结束，
  // 否则会返回 total=0 的空列表被误读为「该关键词没有文章」——
  // 与「命中反爬不静默返回空结果」的契约同族，且更隐蔽（stderr 有提示但 JSON 说 0 条）。
  if (articles.length === 0 && lastError) {
    throw new Error(
      `搜索请求失败：${lastError.message}（未获取到任何文章；这不代表「没有搜到」，` +
      `请检查网络连通性与出口 IP 后重试，或改用 -c 携带浏览器 Cookie 降低被拦截概率）`
    );
  }

  // 客户端按 datetime 二次时间过滤
  let result = articles;
  if (days > 0) {
    const { kept, dropped, undated } = filterByDays(articles, days);
    console.error(`时间窗过滤(最近${days}天): 抓取${articles.length}条 → 命中${kept.length}条，超窗丢弃${dropped}条，无日期跳过${undated}条`);
    if (kept.length === 0) {
      console.error('提示: 时间窗内无匹配文章。数据源按相关度排序、覆盖有限，该关键词近期可能确无收录；请如实告知用户，勿外推。');
    }
    result = kept;
  }

  result = result.slice(0, maxResults);
  
  // 如果需要解析真实URL（浏览器 cookie 一并传入，供直链请求复用以规避 antispider）
  if (resolveRealUrl && result.length > 0) {
    console.error('正在解析真实URL...');
    return await resolveRealUrls(result, cookieStr);
  }

  return result;
}

/**
 * 主函数 - 处理命令行参数
 */
async function main() {
  const args = process.argv.slice(2);

  let cli;
  try {
    cli = parseCliArgs(args);
  } catch (e) {
    // 参数非法：明确报错并以退出码 2 结束，不静默降级为默认值
    console.error(`[错误] ${e.message}`);
    console.error('用法：node search_wechat.js <关键词> [-n 数量] [-d 天数] [-o 文件] [-r] [-c cookie]');
    process.exit(2);
  }
  const { query, num, output, resolveRealUrl, days, cookieStr, fromHtml } = cli;

  // ⚠️ 2026-11-16 修复（建议 2）：原实现只查 SNUID/SUID，**遗漏 SUV** —— 与
  //   get_sogou_cookie.js 的 KEY_COOKIE_NAMES=['SNUID','SUID','SUV'] 构成跨文件契约不一致：
  //   残缺 Cookie（缺 SUV）能绕过本告警直接进入检索，从而稳定触发搜狗反爬
  //   （实测确认 SUV 为搜狗反爬熔断的关键会话级访客标识）。
  // ⚠️ 2026-11-16 修复（SUID 别名兼容）：实测搜狗 Cookie 中 SUID 常以 `cuid` 形式出现（.sogou.com 域），
  //   需兼容该别名，与 get_sogou_cookie.js 的 SUID_ALIASES=['SUID','cuid'] 保持一致。
  if (cookieStr) {
    const missing = [];
    if (!/SNUID=/i.test(cookieStr)) missing.push('SNUID');
    // SUID 可由 SUID 或 cuid 任一满足（与 get_sogou_cookie.js 的 SUID_ALIASES 一致）
    if (!/SUID=/i.test(cookieStr) && !/cuid=/i.test(cookieStr)) missing.push('SUID');
    if (!/SUV=/i.test(cookieStr)) missing.push('SUV');
    if (missing.length) {
      console.error(`[告警] 传入的 Cookie 缺少关键键（${missing.join('/')}），大概率仍触发搜狗反爬；`);
      console.error('       正确姿势：先在浏览器访问 https://www.sogou.com/ 主域，再访问微信搜索页，然后运行');
      console.error('       node scripts/get_sogou_cookie.js（退出码 0 = SNUID/SUID/SUV 三键齐全）后重取。');
    }
  }

  // --from-html 允许不带关键词（结果 query 回退为 '<from-html>'）；仅当既无关键词、也无离线文件时才打印用法。
  if (!query && !fromHtml) {
    console.log(`
微信公众号文章搜索工具（零第三方依赖，可离线运行）

用法:
  node search_wechat.js <关键词> [选项]

选项:
  -n, --num <数量>       返回结果数量（默认10，取值 1-50，超出上限会截断并提示）
  -d, --days <天数>      仅保留最近 N 天内、有可解析发布时间的文章（客户端过滤，0 表示不过滤）
  -o, --output <文件>    输出JSON文件路径
  -r, --resolve-url      解析真实的微信文章URL（会额外请求每个链接）
  -c, --cookie <cookie>  传入从 chrome-devtools（或浏览器手动）取得的 weixin.sogou.com Cookie，用于绕过 antispider
      --from-html <文件> 离线解析本地搜狗结果页 HTML（不发起任何网络请求，不可与 -r 同用）

示例:
  node search_wechat.js "人工智能" -n 20
  node search_wechat.js "ChatGPT" -n 10 -d 365
  node search_wechat.js "人工智能" -n 5 -r
  node search_wechat.js "工程总承包" -n 30 -c "SNUID=xxx; SUGGEST=xxx"
`);
    process.exit(0);
  }
  
  try {
    let articles;
    if (fromHtml) {
      // 离线入口：读取本地 HTML 并直接解析，全程不发起任何网络请求。
      // 未走 -r 直链解析，显式给每篇补 url_resolved=false，交由下游 resolve_midlink 处理中转链接。
      const fs = require('fs');
      const html = fs.readFileSync(fromHtml, 'utf-8');
      // 离线解析同时支持旧入口（ul.news-list）与新入口（article.result-card，www.sogou.com/iweixin）
      let parsedOffline = parseArticlesFromSearchHtml(html, num);
      if (parsedOffline.length === 0) parsedOffline = parseArticlesFromIweixinHtml(html, num);
      articles = parsedOffline.map((a) => ({ ...a, url_resolved: false }));
    } else {
      console.error(`正在搜索: "${query}"...`);
      articles = await searchWechatArticles(query, num, resolveRealUrl, days, cookieStr);
    }

    const result = {
      query: query || '<from-html>',
      total: articles.length,
      articles
    };
    
    const jsonOutput = JSON.stringify(result, null, 2);
    
    if (output) {
      const fs = require('fs');
      fs.writeFileSync(output, jsonOutput, 'utf-8');
      console.error(`结果已保存到: ${output}`);
    }
    
    console.log(jsonOutput);
  } catch (error) {
    console.error('搜索失败:', error.message);
    process.exit(1);
  }
}

// 导出模块供其他脚本使用
module.exports = {
  searchWechatArticles,
  parseArticlesFromSearchHtml,
  parseArticlesFromIweixinHtml,
  parseIweixinArticle,
  isIweixinResultsPage,
  buildIweixinUrl
};

// 如果直接运行此脚本
if (require.main === module) {
  main();
}
