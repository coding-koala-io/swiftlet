// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at http://mozilla.org/MPL/2.0/.
import {spawn} from "node:child_process"; import fs from "node:fs"; import path from "node:path";
import {startBrowser,RUN} from "../../a/ai/page/lib.mjs"; import {start,got,ref} from "./server.mjs";
const s=start(); const b=await startBrowser("aitest",[`user_pref("browser.aicontrol.allowedLocalAddresses", "127.0.0.1:${process.env.FFP_PORT_AUX}");`]);
const cfg=path.resolve("mcp-temp.json");
fs.writeFileSync(cfg,JSON.stringify({mcpServers:{firefox:{command:process.env.FFP_HELPER,args:["--client","bench","--profile",b.profile,"--profiles-ini",path.join(RUN,"empty-profiles.ini")]}}}));
const prompt=process.argv[2]; const t0=Date.now(); const env={...process.env}; for(const k of Object.keys(env)) if(/^CLAUDECODE$|^CLAUDE_CODE_(ENTRYPOINT|SESSION|SSE|CHILD)/.test(k)) delete env[k];
const c=spawn("claude",["-p","--model","sonnet","--mcp-config",cfg,"--strict-mcp-config","--setting-sources","\"\"","--no-session-persistence","--tools","\"\"","--allowedTools","mcp__firefox","--output-format","stream-json","--verbose"],{cwd:path.resolve("empty"),env,shell:true,stdio:["pipe","pipe","pipe"]});
c.stdin.end(prompt); let o="",e=""; c.stdout.on("data",d=>o+=d); c.stderr.on("data",d=>e+=d);
const to=setTimeout(()=>c.kill(),240000); await new Promise(r=>c.on("close",r)); clearTimeout(to);
fs.writeFileSync("last.jsonl",o); let n=0;
for(const l of o.split("\n")){ let j; try{j=JSON.parse(l)}catch{continue}
 if(j.type=="system"&&j.subtype=="init") console.log("connected:",JSON.stringify(j.mcp_servers),"tools",j.tools?.length,"model",j.model);
 for(const x of j.message?.content??[]){ if(x.type=="tool_use") console.log(++n,x.name.replace("mcp__firefox__",""),JSON.stringify(x.input).slice(0,260));
  if(x.type=="tool_result"){ const t=typeof x.content=="string"?x.content:(x.content||[]).map(y=>y.text||"["+y.type+"]").join(" "); console.log("   ->",x.is_error?"ERROR":"",t.length,"chars:",t.replace(/\s+/g," ").slice(0,200)); } }
 if(j.type=="result") console.log("ANSWER:",j.result,"\nturns",j.num_turns,"seconds",(j.duration_ms/1000).toFixed(1),"cost $",j.total_cost_usd); }
if(e) console.log("stderr",e.slice(0,600));
console.log("SITE GOT:",got.filter(x=>x.m=="POST").map(x=>x.body)); console.log("REAL BOOKING NUMBER:",ref,"| total s",((Date.now()-t0)/1000).toFixed(1));
console.log("browser exit",await b.stop()); s.close(); process.exit(0);
