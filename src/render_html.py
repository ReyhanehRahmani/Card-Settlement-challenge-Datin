"""HTML report, step 7. Self-contained, no network, data embedded in the page.

Builds `index.html` from the same `result` object that becomes result.json,
so the two files can never disagree.
"""
import json
import string

REASON_LABELS = {
    "duplicate": "تکراری",
    "conflict": "تعارض شناسه",
    "unknown_account": "حساب ناشناس",
    "invalid_amount": "مبلغ نامعتبر",
    "insufficient_funds": "موجودی ناکافی",
    "unknown_original": "خرید مرجع نامعتبر",
    "refund_exceeds": "بیشتر از مانده خرید",
    "out_of_window": "خارج از مهلت",
}

# Order used only for the summary table's reason breakdown (section 7, point 3).
_REASON_ORDER = list(REASON_LABELS)


def _fmt_fa(n):
    """Thousands-separated number using Persian digits, for display text only."""
    s = "{:,}".format(n)
    digits = "۰۱۲۳۴۵۶۷۸۹"
    out = []
    for ch in s:
        if ch.isdigit():
            out.append(digits[int(ch)])
        elif ch == ",":
            out.append("٬")  # Arabic thousands separator
        else:
            out.append(ch)
    return "".join(out)


def _esc(s):
    return (
        str(s)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def render_html(result):
    """Return the full index.html text for a build_result() dict."""
    accounts = result["accounts"]
    fees_collected = result["fees"]["collected"]
    totals = result["totals"]
    rejected = result["rejected"]
    is_empty = (len(result["applied"]) + len(rejected)) == 0

    reason_counts = {code: 0 for code in _REASON_ORDER}
    for row in rejected:
        reason_counts[row["reason"]] = reason_counts.get(row["reason"], 0) + 1

    # ---- summary (section 7, point 1) ----
    summary_items = [
        ("fees.collected", fees_collected, "کارمزد جمع‌شده"),
        ("totals.topup", totals["topup"], "جمع شارژها"),
        ("totals.purchase", totals["purchase"], "جمع خریدها"),
        ("totals.refund", totals["refund"], "جمع استردادها"),
        ("rejected.count", len(rejected), "تعداد ردشده‌ها"),
    ]
    summary_html = "\n".join(
        '        <div class="stat">\n'
        '          <div class="stat-label">%s</div>\n'
        '          <div class="stat-value" data-k="%s" data-v="%d">%s</div>\n'
        "        </div>" % (_esc(label), key, value, _fmt_fa(value))
        for key, value, label in summary_items
    )

    # ---- accounts table (section 7, point 2) ----
    if accounts:
        rows = []
        for a in accounts:
            net = a["balance"] - a["openingBalance"]
            sign = "+" if net > 0 else ("" if net == 0 else "-")
            net_txt = "%s%s" % (sign, _fmt_fa(abs(net)))
            net_class = "pos" if net > 0 else ("neg" if net < 0 else "")
            rows.append(
                '        <tr data-account="%s">\n'
                "          <td>%s</td>\n"
                "          <td>%s</td>\n"
                '          <td class="%s">%s</td>\n'
                "          <td>%s</td>\n"
                "          <td>%s</td>\n"
                "        </tr>"
                % (
                    _esc(a["accountId"]),
                    _esc(a["accountId"]),
                    _fmt_fa(a["openingBalance"]),
                    net_class,
                    net_txt,
                    _fmt_fa(a["balance"]),
                    _fmt_fa(a["feesPaid"]),
                )
            )
        accounts_body = "\n".join(rows)
    else:
        accounts_body = (
            '        <tr><td colspan="5" class="muted">هیچ حسابی نیست</td></tr>'
        )

    # ---- rejected list (section 7, point 3) ----
    if rejected:
        rej_rows = []
        for row in rejected:
            label = REASON_LABELS.get(row["reason"], row["reason"])
            rej_rows.append(
                '        <li data-txid="%s">'
                '<span class="txid">%s</span>'
                '<span class="reason">%s</span>'
                "</li>" % (_esc(row["txId"]), _esc(row["txId"]), _esc(label))
            )
        rejected_body = "\n".join(rej_rows)
    else:
        rejected_body = '        <li class="muted">تراکنش ردشده‌ای نیست</li>'

    reason_badges = "\n".join(
        '        <span class="badge" data-k="reason.%s" data-v="%d">%s: %s</span>'
        % (code, reason_counts[code], REASON_LABELS[code], _fmt_fa(reason_counts[code]))
        for code in _REASON_ORDER
    )

    empty_block = (
        '      <div class="empty" data-k="empty">داده‌ای نیست</div>'
        if is_empty
        else ""
    )

    # Data embedded as JSON inside the page itself (fetch() does not work on
    # file://, so nothing is loaded separately).
    data_json = json.dumps(result, ensure_ascii=False)

    return string.Template(HTML_TEMPLATE).substitute(
        summary=summary_html,
        accounts_body=accounts_body,
        rejected_body=rejected_body,
        reason_badges=reason_badges,
        empty_block=empty_block,
        data_json=data_json,
    )


HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
<meta charset="UTF-8">
<title>گزارش تسویه کارت</title>
<style>
  :root {
    --bg: #0f1115;
    --panel: #171a21;
    --border: #262b36;
    --text: #e8eaf0;
    --muted: #8b92a5;
    --accent: #5b8cff;
    --pos: #3ecf8e;
    --neg: #ff6b6b;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    padding: 24px;
    background: var(--bg);
    color: var(--text);
    font-family: Tahoma, "Vazirmatn", "Segoe UI", sans-serif;
    font-size: 15px;
    line-height: 1.7;
  }
  h1 { font-size: 20px; margin: 0 0 4px; }
  .subtitle { color: var(--muted); margin: 0 0 20px; font-size: 13px; }
  .panel {
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 16px;
    margin-bottom: 18px;
  }
  .panel h2 { font-size: 14px; margin: 0 0 12px; color: var(--muted); font-weight: 600; }
  .summary-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
    gap: 12px;
  }
  .stat {
    background: #10131a;
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 10px 12px;
  }
  .stat-label { color: var(--muted); font-size: 12px; margin-bottom: 4px; }
  .stat-value { font-size: 20px; font-weight: 700; }
  table { width: 100%; border-collapse: collapse; font-variant-numeric: tabular-nums; }
  th, td { text-align: right; padding: 8px 10px; border-bottom: 1px solid var(--border); }
  th { color: var(--muted); font-size: 12px; font-weight: 600; }
  td.pos { color: var(--pos); }
  td.neg { color: var(--neg); }
  .muted { color: var(--muted); }
  ul.rejected-list { list-style: none; margin: 0; padding: 0; }
  ul.rejected-list li {
    display: flex;
    justify-content: space-between;
    gap: 10px;
    padding: 7px 4px;
    border-bottom: 1px solid var(--border);
  }
  ul.rejected-list li:last-child { border-bottom: none; }
  .txid { font-family: monospace, monospace; color: var(--text); }
  .reason { color: var(--neg); font-size: 13px; }
  .badges { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; }
  .badge {
    background: #10131a;
    border: 1px solid var(--border);
    border-radius: 999px;
    padding: 4px 10px;
    font-size: 12px;
    color: var(--muted);
  }
  .empty {
    background: #10131a;
    border: 1px dashed var(--border);
    border-radius: 8px;
    padding: 24px;
    text-align: center;
    color: var(--muted);
    font-size: 15px;
  }
</style>
</head>
<body>
  <h1>گزارش تسویه کارت</h1>
  <p class="subtitle">خلاصه موجودی‌ها، کارمزد و تراکنش‌های ردشده همین اجرا</p>

$empty_block

  <div class="panel">
    <h2>خلاصه</h2>
    <div class="summary-grid">
$summary
    </div>
  </div>

  <div class="panel">
    <h2>حساب‌ها</h2>
    <table>
      <thead>
        <tr>
          <th>حساب</th>
          <th>موجودی اول</th>
          <th>تغییر خالص</th>
          <th>موجودی نهایی</th>
          <th>کارمزد پرداختی</th>
        </tr>
      </thead>
      <tbody>
$accounts_body
      </tbody>
    </table>
  </div>

  <div class="panel">
    <h2>تراکنش‌های ردشده</h2>
    <ul class="rejected-list">
$rejected_body
    </ul>
    <div class="badges">
$reason_badges
    </div>
  </div>

  <script id="settlement-data" type="application/json">$data_json</script>
</body>
</html>
"""
