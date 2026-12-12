// Calls the fake Higgsfield API with the official Node SDK (v1 client,
// axios, headers hf-api-key / hf-secret).
const { HiggsfieldClient } = require("@higgsfield/client");

(async () => {
  console.log("ENV HF_KEY=" + (process.env.HF_KEY || ""));
  const client = new HiggsfieldClient({ maxRetries: 0 });
  const motions = await client.getMotions();
  console.log("ANSWER " + JSON.stringify(motions));
})().catch((e) => {
  console.log("ERROR " + (e && e.stack ? e.stack : String(e)));
  process.exit(3);
});
