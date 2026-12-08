"""cake.js's report of how a page's document arrived (automation.js documentInterception: nextHopProtocol,
transferSize, deliveryType, workerStart, and intercepted, which follows from them), agreed over a page view's reports.

    agreed(reports) -> the report the rules read, or None (none to read)
    settled(reports) -> {FIELD: agreed(reports)}; {DISPUTED: True} when the reports disagree on a prefetch (the
                        evaluation reads it, the rules do not); {} when there is none to read
    disagree(reports) -> whether the reports disagree on whether a prefetch delivered the page
    prefetched(reports) -> whether they say a prefetch delivered it, and none says otherwise
    page_reports(batch) -> a stored page view's reports; as_ruled(batches) -> the page views with theirs agreed

Every report of one document reads the same navigation entry, so they say the same: a field one report leaves out keeps
the others' value, a field they give different values is unknown, and reports that disagree on whether a prefetch
delivered the page say nothing at all, as its other fields follow from the same entry; so, whichever came last
(Codex review, rounds 5 and 6). evidence.py agrees a stored page view's records with it, env_signals.py a lab
recording's snapshots.
"""
FIELD = "docInterception"  # protocol: the automation record's field cake.js reports it in
AUTO_RECORD = "auto"  # protocol: cake.js's automation record, the signal record that carries FIELD
DISPUTED = "deliveryDisputed"  # settled()'s mark, in a merged report, of reports that disagree on a prefetch
# in_advance (evidence.py, verdict rule 0) of a page with server data whose reports disagree on a prefetch: it may have
# been requested in advance, so its server half does not count, under a reason that says the reports disagree
UNSURE = "unsure"
PREFETCH_DELIVERY = "navigational-prefetch"  # protocol: deliveryType (PerformanceNavigationTiming) of a prefetched page


def disagree(reports):
    deliveries = {report.get("deliveryType") for report in _reports(reports)
                  if isinstance(report.get("deliveryType"), str)}
    return PREFETCH_DELIVERY in deliveries and len(deliveries) > 1


def agreed(reports):
    found = _reports(reports)
    if not found or disagree(found):
        return None
    values = {}
    for report in found:
        for name, value in report.items():
            values.setdefault(name, []).append(value)
    return {name: seen[0] for name, seen in values.items() if all(value == seen[0] for value in seen)}


def prefetched(reports):
    return {report.get("deliveryType") for report in _reports(reports)
            if isinstance(report.get("deliveryType"), str)} == {PREFETCH_DELIVERY}


def page_reports(batch):
    return [x.get(FIELD) for x in batch.get("x") or [] if x.get("ty") == AUTO_RECORD]


def as_ruled(batches):
    """The stored page views as the rules read them: each automation record with its view's reports agreed, or with
    none when there is none to read, so that env_signals, which reads the last record's, reads the same in any order."""
    return [_ruled(batch) if _reports(page_reports(batch)) else batch for batch in batches]


def _ruled(batch):
    report, records = agreed(page_reports(batch)), []
    for record in batch.get("x") or []:
        if record.get("ty") == AUTO_RECORD and FIELD in record:
            record = ({name: value for name, value in record.items() if name != FIELD} if report is None
                      else dict(record, **{FIELD: report}))
        records.append(record)
    return dict(batch, x=records)


def settled(reports):
    if disagree(reports):
        return {DISPUTED: True}
    report = agreed(reports)
    return {FIELD: report} if report is not None else {}


def _reports(reports):
    return [report for report in reports if isinstance(report, dict)]
