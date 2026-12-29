// Usage: node linear.mjs <team key>   (read-only: prints the name of the team that LINEAR_API_KEY can read)
import { env } from "./env.mjs";
const r = await fetch("https://api.linear.app/graphql", {
  method: "POST",
  headers: { Authorization: env.LINEAR_API_KEY, "Content-Type": "application/json" },
  body: JSON.stringify({ query: "query($key: String!) { teams(filter: { key: { eq: $key } }) { nodes { name } } }", variables: { key: process.argv[2] } }),
});
const team = (await r.json()).data?.teams.nodes[0];
if (!team) throw new Error(`Linear: no team ${process.argv[2]} for this key (HTTP ${r.status})`);
console.log(team.name);
