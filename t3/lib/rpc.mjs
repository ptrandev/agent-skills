// Calls T3 Code over its WebSocket. Input: a JSON list of [tag, payload] on stdin. A tag that ends with "subscribe" returns the first value.
import { readFileSync } from "node:fs";
const origin = process.env.T3_ORIGIN ?? "http://127.0.0.1:3773";
const answer = await fetch(new URL("/api/auth/websocket-ticket", origin), { method: "POST", headers: { authorization: `Bearer ${process.env.T3_TOKEN}` } });
if (!answer.ok) throw new Error(`T3 Code refused the token: ${answer.status}`);
const { ticket } = await answer.json();
const url = new URL(`/ws?orchestrationProtocol=2&wsTicket=${encodeURIComponent(ticket)}`, origin.replace("http", "ws"));
const socket = new WebSocket(url), waiting = new Map();
setTimeout(() => { console.error("T3 Code did not answer in 60 seconds"); process.exit(1); }, 60000).unref();
socket.onmessage = ({ data }) => {
  for (const message of [JSON.parse(data)].flat()) {
    if (message._tag === "Ping") socket.send('{"_tag":"Pong"}');
    if (message._tag === "Exit") waiting.get(message.requestId)?.(message.exit);
    if (message._tag === "Chunk") waiting.get(message.requestId)?.({ _tag: "Success", value: message.values[0] });
  }
};
await new Promise((open, fail) => { socket.onopen = open; socket.onerror = () => fail(new Error("no connection to T3 Code")); });
const results = [];
for (const [index, [tag, payload]] of JSON.parse(readFileSync(0, "utf8")).entries()) {
  const id = String(index + 1);
  results.push(await new Promise((done) => { waiting.set(id, done); socket.send(JSON.stringify({ _tag: "Request", id, tag, payload, headers: [] })); }));
}
console.log(JSON.stringify(results));
socket.close();
