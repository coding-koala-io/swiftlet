// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at http://mozilla.org/MPL/2.0/.
// Form controls through the real helper: date, time, datetime-local, color and
// range fields take their value from type (the repair), plus a survey of the
// other usual controls. Before the repair (AIDATE_FIREFOX=.../ff-base) the
// value-field checks fail; after, all pass. Exit code = number of failures.
import { Helper, PORT, startBrowser, startServer } from "./lib_controls.mjs";

const L = `http://127.0.0.1:${PORT}`;
const results = [];
const survey = [];
const check = (name, ok, detail = "") => {
  results.push({ name, ok });
  console.log(`${ok ? "PASS" : "FAIL"} ${name}${detail ? ` -- ${String(detail).replace(/\s+/g, " ").slice(0, 300)}` : ""}`);
};
const note = (control, works, detail) => {
  survey.push({ control, works });
  console.log(`SURVEY ${works ? "works" : "DOES NOT WORK"}: ${control}${detail ? ` -- ${String(detail).replace(/\s+/g, " ").slice(0, 240)}` : ""}`);
};
const refOf = (text, re) => text.split("\n").filter(l => re.test(l)).map(l => /\[(e\d+)\]/.exec(l)?.[1]).find(Boolean);

const server = await startServer();
const b = await startBrowser("controls");
const h = new Helper(b.profile);
try {
  const open = await h.call("tab_open", { url: `${L}/controls` });
  const tab = /tab=(t\d+)/.exec(open.text)?.[1];
  await new Promise(r => setTimeout(r, 600));
  let snap = (await h.call("snapshot", { tab })).text;
  const line = re => snap.split("\n").find(l => /^\[e\d+\]/.test(l) && re.test(l)) ?? "";
  const ref = re => refOf(snap, re);
  // Every snapshot (and page view) makes the references of the one before expire.
  const log = async () => {
    snap = (await h.call("snapshot", { tab })).text;
    // The page's log: one list item per event, after the "Log" heading.
    return snap.slice(snap.lastIndexOf("Log"));
  };

  // 1. the repair
  check("snapshot shows type and format of a date field", /input-date "Check-in" empty .*format=YYYY-MM-DD min=2027-01-01 max=2027-12-31/.test(line(/Check-in/)), line(/Check-in/));
  check("snapshot shows format of colour and range", /format=#rrggbb/.test(line(/Ribbon colour/)) && /slider "Volume" value="6".*format=number min=0 max=10 step=2/.test(line(/Volume/)), `${line(/Ribbon/)} | ${line(/Volume/)}`);
  const view = (await h.call("page_view", { tab })).text;
  check("page view shows type and format", /input-date "Check-in" empty .*format=YYYY-MM-DD/.test(view) && /input-time "Arrival time" empty .*format=HH:MM/.test(view), view.split("\n").find(l => /Check-in/.test(l)));
  snap = (await h.call("snapshot", { tab })).text;

  const date = await h.call("type", { tab, ref: ref(/Check-in/), text: "2027-02-14" });
  check("type sets a date field and the answer shows its value", !date.isError && /value="2027-02-14"/.test(date.text), date.text);
  const time = await h.call("type", { tab, ref: ref(/Arrival time/), text: "21:00" });
  const dtl = await h.call("type", { tab, ref: ref(/Table at/), text: "2027-02-14T21:00" });
  const col = await h.call("type", { tab, ref: ref(/Ribbon colour/), text: "#336699" });
  const rng = await h.call("type", { tab, ref: ref(/Volume/), text: "8" });
  check("time, datetime-local, colour and range are set", [time, dtl, col, rng].every(r => !r.isError) && /value="21:00"/.test(time.text) && /value="2027-02-14T21:00"/.test(dtl.text) && /value="#336699"/.test(col.text) && /value="8"/.test(rng.text), [time, dtl, col, rng].map(r => r.text.split("\n")[0]).join(" | "));
  const l1 = await log();
  check("the page gets trusted input and change events", ["checkin", "arrival", "table", "ribbon", "vol"].every(id => l1.includes(`input:${id}:trusted`) && new RegExp(`change:${id}:trusted=`).test(l1)), l1);
  check("a React-style controlled field notices the new value", /react:checkin=2027-02-14/.test(l1) && /react:vol=8/.test(l1) && /react:ribbon=#336699/.test(l1), l1);

  const badDate = await h.call("type", { tab, ref: ref(/Check-in/), text: "14/02/2027" });
  check("wrong format: short error naming the format with an example", badDate.isError && /YYYY-MM-DD/.test(badDate.text) && /2027-02-14/.test(badDate.text), badDate.text);
  const badCol = await h.call("type", { tab, ref: ref(/Ribbon colour/), text: "blue" });
  check("wrong colour format names #rrggbb", badCol.isError && /#rrggbb/.test(badCol.text), badCol.text);
  const early = await h.call("type", { tab, ref: ref(/Check-in/), text: "2026-12-01" });
  check("min/max are respected (date before min refused)", early.isError && /min 2027-01-01/.test(early.text), early.text);
  const step = await h.call("type", { tab, ref: ref(/Volume/), text: "7" });
  const high = await h.call("type", { tab, ref: ref(/Volume/), text: "11" });
  check("range: step and max are respected", step.isError && /step 2/.test(step.text) && high.isError && /max 10/.test(high.text), `${step.text} | ${high.text}`);
  const ro = await h.call("type", { tab, ref: ref(/Fixed day/), text: "2027-04-04" });
  check("read-only date field is refused", ro.isError && /read-only/.test(ro.text), ro.text);
  const dis = await h.call("type", { tab, ref: ref(/Closed day/), text: "2027-04-04" });
  check("disabled date field is refused", dis.isError && /disabled/.test(dis.text), dis.text);
  const card = await h.call("type", { tab, ref: ref(/Card expiry date/), text: "2029-01-31" });
  check("typing guard still refuses a card field of date type", card.isError && /card|refused/i.test(card.text), card.text);
  const key = await h.call("type", { tab, ref: ref(/Check-in/), text: "2027-02-15", submit: true });
  check("submit with a value field is refused with a hint", key.isError && /click/.test(key.text), key.text);
  snap = (await h.call("snapshot", { tab })).text;
  check("values stay as set after the refusals", /value="2027-02-14"/.test(line(/Check-in/)) && /value="8"/.test(line(/Volume/)) && !/submitted/.test(snap), `${line(/Check-in/)} | ${line(/Volume/)}`);

  // 2. survey of the other usual controls (listed, not all required to work)
  const mon = await h.call("type", { tab, ref: ref(/Billing month/), text: "2027-02" });
  note("month (a text box in desktop Firefox)", !mon.isError && /value="2027-02"/.test(mon.text), mon.text.split("\n")[0]);
  const wk = await h.call("type", { tab, ref: ref(/"Week"/), text: "2027-W07" });
  note("week (a text box in desktop Firefox)", !wk.isError && /value="2027-W07"/.test(wk.text), wk.text.split("\n")[0]);
  const num = await h.call("type", { tab, ref: ref(/Guests/), text: "3" });
  note("number", !num.isError && /value="3"/.test(num.text), num.text.split("\n")[0]);
  const ex1 = await h.call("select", { tab, ref: ref(/Extras/), option: "Breakfast" });
  const ex2 = await h.call("select", { tab, ref: ref(/Extras/), option: "Parking" });
  snap = (await h.call("snapshot", { tab })).text;
  const opts = snap.split("\n").filter(l => /option "(Breakfast|Parking)" selected/.test(l)).length;
  note("multi-select (select one option at a time, adds)", !ex1.isError && !ex2.isError && opts == 2, `${ex2.text.split("\n")[0]}; selected ${opts}`);
  const rad = await h.call("click", { tab, ref: refOf(snap, /radio "Double"/) });
  const chk = await h.call("click", { tab, ref: refOf(snap, /checkbox "Send news"/) });
  snap = (await h.call("snapshot", { tab })).text;
  note("radio (click)", !rad.isError && /radio "Double" checked/.test(snap), rad.text.split("\n")[0]);
  note("checkbox (click)", !chk.isError && /checkbox "Send news" checked/.test(snap), chk.text.split("\n")[0]);
  const ta = await h.call("type", { tab, ref: refOf(snap, /textbox "Notes"/), text: "Quiet room\nplease" });
  note("textarea (with a line break)", !ta.isError && /Quiet room/.test(ta.text), ta.text.split("\n")[0]);
  const city = await h.call("type", { tab, ref: refOf(snap, /"City"/), text: "Sydney" });
  note("datalist (typed text)", !city.isError && /value="Sydney"/.test(city.text), city.text.split("\n")[0]);
  const ce = await h.call("type", { tab, ref: refOf(snap, /textbox "Message to host"/), text: "Hello host" });
  const l2 = await log();
  note("contenteditable", !ce.isError && /input:ce=Hello host/.test(l2), `${ce.text.split("\n")[0]} `);
  const rt = await h.call("click", { tab, ref: refOf(snap, /combobox "Room type"/) });
  snap = (await h.call("snapshot", { tab })).text;
  const seaRef = refOf(snap, /option "Sea view"/);
  const sea = seaRef ? await h.call("click", { tab, ref: seaRef }) : { isError: true, text: "option not in snapshot" };
  note("combobox built by script (click open, click option)", !rt.isError && !sea.isError && /combo=Sea view/.test(await log()), sea.text.split("\n")[0]);
  snap = (await h.call("snapshot", { tab })).text;
  const nick = await h.call("type", { tab, ref: refOf(snap, /"Nickname"/), text: "Ada" });
  note("label-wrapped input", !nick.isError && /value="Ada"/.test(nick.text), nick.text.split("\n")[0]);
  const shRef = refOf(snap, /"Shadow name"/);
  const sh = shRef ? await h.call("type", { tab, ref: shRef, text: "Bo" }) : { isError: true, text: "not in snapshot" };
  note("field in shadow DOM", !sh.isError && /value="Bo"/.test(sh.text), sh.text.split("\n")[0]);
  const fcRef = refOf(snap, /"Frame code"/);
  const fc = fcRef ? await h.call("type", { tab, ref: fcRef, text: "F42" }) : { isError: true, text: "not in snapshot" };
  note("field in a same-site iframe", !fc.isError && /value="F42"/.test(fc.text), fc.text.split("\n")[0]);
  const lateRef = refOf(snap, /"Late code"/);
  const late = lateRef ? await h.call("type", { tab, ref: lateRef, text: "L7" }) : { isError: true, text: "not in snapshot" };
  note("field a script adds after load", !late.isError && /value="L7"/.test(late.text), late.text.split("\n")[0]);
  await h.call("tab_close", { tab });
} finally {
  await h.close();
  console.log("browser exit", await b.stop());
  server.close();
}
const failed = results.filter(r => !r.ok).length;
console.log(`survey: ${survey.filter(s => s.works).length} of ${survey.length} work`);
console.log(`${results.length - failed} passed, ${failed} failed`);
process.exit(failed);
