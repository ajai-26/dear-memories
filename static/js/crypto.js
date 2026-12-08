/* Client-side envelope encryption: AES-256-GCM + RSA-OAEP-SHA-256. */
const DearCrypto = (() => {
  const enc = new TextEncoder();
  const dec = new TextDecoder();

  function toB64(buf) {
    const bytes = new Uint8Array(buf);
    let binary = "";
    for (let i = 0; i < bytes.length; i += 0x8000) {
      binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
    }
    return btoa(binary);
  }
  function fromB64(value) {
    const binary = atob(value);
    const bytes = new Uint8Array(binary.length);
    for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
    return bytes.buffer;
  }
  async function encryptObject(value) {
    const keyInfo = await fetch("/public-key.json", {cache: "no-store"});
    if (!keyInfo.ok) throw new Error("The owner's encryption key is not configured yet.");
    const keyJson = await keyInfo.json();
    if (!keyJson.spki) throw new Error("Public key file is invalid. Ask the owner to finish setup.");
    const publicKey = await crypto.subtle.importKey(
      "spki", fromB64(keyJson.spki),
      {name: "RSA-OAEP", hash: "SHA-256"}, false, ["encrypt"]
    );
    const aesKey = await crypto.subtle.generateKey({name: "AES-GCM", length: 256}, true, ["encrypt"]);
    const iv = crypto.getRandomValues(new Uint8Array(12));
    const plain = enc.encode(JSON.stringify(value));
    const cipher = await crypto.subtle.encrypt({name: "AES-GCM", iv}, aesKey, plain);
    const rawAes = await crypto.subtle.exportKey("raw", aesKey);
    const wrapped = await crypto.subtle.encrypt({name: "RSA-OAEP"}, publicKey, rawAes);
    return {version: 1, wrappedKey: toB64(wrapped), iv: toB64(iv), ciphertext: toB64(cipher)};
  }
  async function decryptEnvelope(envelope, privateKeyJson) {
    const privateKey = await crypto.subtle.importKey(
      "pkcs8", fromB64(privateKeyJson.pkcs8),
      {name: "RSA-OAEP", hash: "SHA-256"}, false, ["decrypt"]
    );
    const rawAes = await crypto.subtle.decrypt(
      {name: "RSA-OAEP"}, privateKey, fromB64(envelope.wrappedKey)
    );
    const aesKey = await crypto.subtle.importKey(
      "raw", rawAes, {name: "AES-GCM"}, false, ["decrypt"]
    );
    const plain = await crypto.subtle.decrypt(
      {name: "AES-GCM", iv: new Uint8Array(fromB64(envelope.iv))},
      aesKey, fromB64(envelope.ciphertext)
    );
    return JSON.parse(dec.decode(plain));
  }
  return {encryptObject, decryptEnvelope};
})();
