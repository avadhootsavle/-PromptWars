export function summarizeLedgerByMethod(entries, selectedDate) {
  const totals = new Map();

  for (const entry of entries) {
    if (entry.date !== selectedDate) continue;

    const method = entry.method || "unspecified";
    const bucket = totals.get(method) || { incoming: 0, outgoing: 0 };
    bucket[entry.kind === "payment" ? "incoming" : "outgoing"] += entry.amount;
    totals.set(method, bucket);
  }

  return totals;
}
