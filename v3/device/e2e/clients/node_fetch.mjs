// GET with Node's built-in fetch; argv[2] is the URL.
const url = process.argv[2];
console.log("ENV HF_KEY=" + (process.env.HF_KEY || ""));
try {
  const r = await fetch(url, { headers: { Authorization: "Key " + (process.env.HF_KEY || "") } });
  console.log("STATUS " + r.status);
  console.log("ANSWER " + (await r.text()));
} catch (e) {
  const cause = e && e.cause ? " cause: " + (e.cause.code || "") + " " + e.cause.message : "";
  console.log("ERROR " + String(e) + cause);
  process.exit(3);
}
