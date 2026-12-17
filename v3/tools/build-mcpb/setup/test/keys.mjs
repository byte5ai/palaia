// Ed25519 key pairs for the tests, in the OpenSSH formats ssh2 reads.
//
// Not ssh2's utils.generateKeyPairSync("ed25519"): in ssh2 1.17.0 it strips
// every leading zero byte of the public key's BIT STRING, not only the
// unused-bits byte, so a key whose public half starts with 0x00 (one in 256)
// comes out malformed ("Malformed OpenSSH private key") and a test that used
// it failed at random. Here Node's own key is written out as OpenSSH's
// unencrypted private key format (PROTOCOL.key) and its public key line.

import crypto from "node:crypto";

function sshString(buf) {
  const len = Buffer.alloc(4);
  len.writeUInt32BE(buf.length);
  return Buffer.concat([len, buf]);
}

export function ed25519KeyPair() {
  const { publicKey, privateKey } = crypto.generateKeyPairSync("ed25519");
  const pub = Buffer.from(publicKey.export({ format: "jwk" }).x, "base64url");
  const seed = Buffer.from(privateKey.export({ format: "jwk" }).d, "base64url");
  const name = Buffer.from("ssh-ed25519");
  const pubBlob = Buffer.concat([sshString(name), sshString(pub)]);
  const check = crypto.randomBytes(4);
  let secret = Buffer.concat([
    check,
    check,
    sshString(name),
    sshString(pub),
    sshString(Buffer.concat([seed, pub])),
    sshString(Buffer.from("palaia-test")),
  ]);
  const padding = [];
  for (let i = 1; (secret.length + padding.length) % 8 !== 0; i++) padding.push(i);
  secret = Buffer.concat([secret, Buffer.from(padding)]);
  const body = Buffer.concat([
    Buffer.from("openssh-key-v1\0"),
    sshString(Buffer.from("none")),
    sshString(Buffer.from("none")),
    sshString(Buffer.alloc(0)),
    Buffer.from([0, 0, 0, 1]),
    sshString(pubBlob),
    sshString(secret),
  ]);
  const lines = body.toString("base64").match(/.{1,70}/g).join("\n");
  return {
    private: `-----BEGIN OPENSSH PRIVATE KEY-----\n${lines}\n-----END OPENSSH PRIVATE KEY-----\n`,
    public: `ssh-ed25519 ${pubBlob.toString("base64")} palaia-test`,
  };
}
