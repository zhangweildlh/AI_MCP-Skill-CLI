/* legado-source-doctor 本地 JS 沙箱运行器（方案 A′ 组件③ 的 Node 侧）。
 *
 * 协议：stdin 读入 JSON {script, env, timeoutMs}；stdout 输出一行 JSON
 *       {ok, result, error}。
 * 设计：Legado 的 @js:/<js> 脚本按函数体执行（return 值即规则结果）；
 *       注入 result/source/key/page/baseUrl/book 与 java.* 常用 shim；
 *       网络类 java API 一律抛 JAVA_NET_API_UNSUPPORTED（能力层预判 NEEDS_APP 回退手机端）。
 */
const vm = require("vm");

function readStdin() {
  return new Promise((resolve) => {
    let buf = "";
    process.stdin.setEncoding("utf8");
    process.stdin.on("data", (c) => { buf += c; });
    process.stdin.on("end", () => resolve(buf));
  });
}

function makeJava(store) {
  const unsupported = (name) => () => { throw new Error("JAVA_NET_API_UNSUPPORTED:" + name); };
  return {
    base64Decode: (s) => Buffer.from(String(s == null ? "" : s), "base64").toString("latin1"),
    base64Encode: (s) => Buffer.from(String(s == null ? "" : s), "utf8").toString("base64"),
    base64DecodeToString: (s) => Buffer.from(String(s == null ? "" : s), "base64").toString("utf8"),
    md5Encode: (s) => require("crypto").createHash("md5").update(String(s), "utf8").digest("hex"),
    md5Encode16: (s) => require("crypto").createHash("md5").update(String(s), "utf8").digest("hex").substr(8, 16),
    hexDecodeToString: (s) => Buffer.from(String(s == null ? "" : s), "hex").toString("utf8"),
    hexEncodeToString: (s) => Buffer.from(String(s == null ? "" : s), "utf8").toString("hex"),
    strToBytes: (s) => Array.from(Buffer.from(String(s == null ? "" : s), "utf8")),
    bytesToStr: (b) => Buffer.from(b || []).toString("utf8"),
    put: (k, v) => { store[String(k)] = v; return v; },
    get: (k) => (Object.prototype.hasOwnProperty.call(store, String(k)) ? store[String(k)] : ""),
    log: () => {},
    ajax: unsupported("ajax"),
    ajaxAll: unsupported("ajaxAll"),
    connect: unsupported("connect"),
    getCookie: unsupported("getCookie"),
    putCookie: unsupported("putCookie"),
    removeCookie: unsupported("removeCookie"),
    webView: unsupported("webView"),
    webViewGetSource: unsupported("webViewGetSource"),
    webViewGetOverrideUrl: unsupported("webViewGetOverrideUrl"),
    webViewGetSourceExt: unsupported("webViewGetSourceExt"),
    getFromMemory: unsupported("getFromMemory"),
    putToMemory: unsupported("putToMemory"),
  };
}

async function main() {
  const raw = await readStdin();
  let req;
  try {
    req = JSON.parse(raw || "{}");
  } catch (e) {
    process.stdout.write(JSON.stringify({ ok: false, result: "", error: "BAD_INPUT:" + e.message }));
    return;
  }
  const env = req.env || {};
  const store = {};
  const sandbox = {
    __proto__: null,
    result: env.result == null ? "" : env.result,
    source: env.source || "",
    key: env.key == null ? "" : env.key,
    page: env.page == null ? 1 : env.page,
    baseUrl: env.baseUrl || "",
    book: env.book || {},
    java: makeJava(store),
    console: { log: () => {}, error: () => {}, warn: () => {} },
    __out: undefined,
  };
  sandbox.globalThis = sandbox;
  const timeout = Math.max(50, Math.min(15000, Number(req.timeoutMs) || 8000));
  const code = "(function(){\n" + String(req.script || "") + "\n})()";
  try {
    const ctx = vm.createContext(sandbox);
    const res = vm.runInNewContext(code, ctx, { timeout });
    let out = res;
    if (out !== null && typeof out === "object") {
      out = JSON.stringify(out);
    }
    process.stdout.write(JSON.stringify({ ok: true, result: out == null ? "" : String(out), error: "" }));
  } catch (e) {
    process.stdout.write(JSON.stringify({ ok: false, result: "", error: String((e && e.message) || e) }));
  }
}

main();
