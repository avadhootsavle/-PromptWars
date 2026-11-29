import assert from "node:assert/strict";
import { summarizeLedgerByMethod } from "../dist/ledger-summary.mjs";

const rows = [
  { date: "2026-11-29", method: "upi", kind: "payment", amount: 120.5 },
  { date: "2026-11-29", method: "upi", kind: "expense", amount: 20 },
  { date: "2026-11-29", method: "cash", kind: "withdrawal", amount: 10 },
  { date: "2026-11-28", method: "cash", kind: "payment", amount: 900 },
  { date: "2026-11-29", kind: "payment", amount: 5 },
];

const totals = summarizeLedgerByMethod(rows, "2026-11-29");
assert.deepEqual(totals.get("upi"), { incoming: 120.5, outgoing: 20 });
assert.deepEqual(totals.get("cash"), { incoming: 0, outgoing: 10 });
assert.deepEqual(totals.get("unspecified"), { incoming: 5, outgoing: 0 });
assert.equal(totals.has("bank"), false);
assert.equal(summarizeLedgerByMethod(rows, "2026-11-27").size, 0);

let visited = 0;
function* trackedEntries() {
  for (const row of rows) {
    visited += 1;
    yield row;
  }
}
summarizeLedgerByMethod(trackedEntries(), "2026-11-29");
assert.equal(visited, rows.length, "The ledger should be scanned once.");

console.log("Ledger summary checks passed.");
