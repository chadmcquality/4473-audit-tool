"""HTML dashboard section for NFA Transfer Reconciliation (snapshot at generation time)."""

import html
import json
from pathlib import Path

import nfa_reconciliation as nr


def _e(v):
    return html.escape("" if v is None else str(v), quote=True)


def _link(path, label, page=None):
    if not path:
        return ""
    try:
        uri = Path(path).resolve().as_uri()
    except (OSError, ValueError):
        return ""
    if page and int(page) > 1:
        uri += f"#page={int(page)}"
    return f'<a class="nfar-link" href="{_e(uri)}" target="_blank" rel="noopener">{_e(label)}</a>'


_CSS = """<style>
#nfa-reconciliation .nfar-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:8px;margin:10px 0}
#nfa-reconciliation .nfar-tile{border:1px solid #c9d1d9;border-radius:6px;background:#fff;padding:8px;text-align:left;cursor:pointer;font-size:12px;color:#24292f}
#nfa-reconciliation .nfar-tile b{display:block;font-size:20px}
#nfa-reconciliation .nfar-tile.on{border-color:#0969da;background:#ddf4ff}
#nfa-reconciliation .nfar-bar{display:flex;flex-wrap:wrap;gap:8px;align-items:flex-end;margin:8px 0;font-size:12px}
#nfa-reconciliation table{width:100%;border-collapse:collapse;font-size:12px}
#nfa-reconciliation th,#nfa-reconciliation td{border:1px solid #d0d7de;padding:5px;text-align:left;vertical-align:top}
#nfa-reconciliation .nfar-link{display:inline-block;margin:2px 6px 2px 0}
#nfa-reconciliation .nfar-note{font-size:12px;color:#57606a}
#nfa-reconciliation .nfar-tag{background:#fff1e5;color:#9a3412;padding:1px 5px;border-radius:4px;white-space:nowrap}
</style>"""

_JS = r"""<script>
(function(){
  var root=document.getElementById('nfa-reconciliation'); if(!root) return;
  var data=JSON.parse(document.getElementById('nfar-data').textContent);
  var bucket='applicable';
  function $(id){return document.getElementById(id);}
  function apply(){
    var s=$('nfar-start').value,e=$('nfar-end').value,c=$('nfar-class').value,m=$('nfar-method').value,f=$('nfar-format').value,r=$('nfar-status').value,n=0;
    root.querySelectorAll('tr.nfar-row').forEach(function(tr){
      var d=tr.dataset, ok=d.b.split(' ').indexOf(bucket)>=0;
      if(ok&&(s||e)) ok=!!d.d&&(!s||d.d>=s)&&(!e||d.d<=e);
      if(ok&&c) ok=d.c===c; if(ok&&m) ok=d.m===m; if(ok&&f) ok=d.f===f; if(ok&&r) ok=d.r===r;
      tr.style.display=ok?'':'none'; if(ok)n++;
    });
    root.querySelectorAll('.nfar-tile').forEach(function(t){t.classList.toggle('on',t.dataset.b===bucket);});
    $('nfar-shown').textContent=n+' record(s) shown';
  }
  root.querySelectorAll('.nfar-tile').forEach(function(t){t.addEventListener('click',function(){bucket=t.dataset.b;apply();});});
  root.querySelectorAll('.nfar-filter').forEach(function(x){x.addEventListener('change',apply);});
  $('nfar-clear').addEventListener('click',function(){root.querySelectorAll('.nfar-filter').forEach(function(x){x.value='';});apply();});
  function rows(sel){
    if(!sel) return data.rows.map(function(x){return x.v;});
    var ids={}; root.querySelectorAll('.nfar-pick:checked').forEach(function(x){ids[x.value]=1;});
    return data.rows.filter(function(x){return ids[x.id];}).map(function(x){return x.v;});
  }
  function need(r){ if(!r.length){alert('No reviewed report rows to export.');return false;} return true; }
  function tsv(r){return [data.cols].concat(r).map(function(x){return x.map(function(c){return String(c).replace(/[\t\r\n]+/g,' ');}).join('\t');}).join('\r\n');}
  function copy(r){
    if(!need(r))return; var t=tsv(r), ta=document.createElement('textarea');
    ta.value=t; ta.style.position='fixed'; ta.style.opacity='0'; document.body.appendChild(ta); ta.select();
    var ok=false; try{ok=document.execCommand('copy');}catch(err){}
    document.body.removeChild(ta);
    var done=function(){$('nfar-msg').textContent='Copied '+r.length+' row(s).';};
    if(ok)done(); else if(navigator.clipboard)navigator.clipboard.writeText(t).then(done,function(){alert('Copy failed. Use Export CSV.');});
    else alert('Copy failed. Use Export CSV.');
  }
  $('nfar-copy-all').addEventListener('click',function(){copy(rows(false));});
  $('nfar-copy-sel').addEventListener('click',function(){copy(rows(true));});
  $('nfar-csv').addEventListener('click',function(){
    var r=rows(false); if(!need(r))return;
    var q=function(c){c=String(c);return /[",\r\n]/.test(c)?'"'+c.replace(/"/g,'""')+'"':c;};
    var t=[data.cols].concat(r).map(function(x){return x.map(q).join(',');}).join('\r\n')+'\r\n';
    var a=document.createElement('a'); a.href=URL.createObjectURL(new Blob([t],{type:'text/csv'})); a.download='nfa_reviewed_report.csv';
    document.body.appendChild(a); a.click(); document.body.removeChild(a);
  });
  $('nfar-print').addEventListener('click',function(){
    var r=rows(false); if(!need(r))return;
    var esc=function(c){var d=document.createElement('div');d.textContent=c;return d.innerHTML;};
    var w=window.open('','_blank'); if(!w){alert('Allow pop-ups to print.');return;}
    w.document.write('<html><head><title>NFA Reviewed Report</title><style>body{font-family:Arial}table{border-collapse:collapse;width:100%}th,td{border:1px solid #444;padding:6px;font-size:12px;text-align:left}</style></head><body><h2>NFA Reviewed Report</h2><table><tr>'+
      data.cols.map(function(c){return '<th>'+esc(c)+'</th>';}).join('')+'</tr>'+
      r.map(function(x){return '<tr>'+x.map(function(c){return '<td>'+esc(c)+'</td>';}).join('')+'</tr>';}).join('')+'</table></body></html>');
    w.document.close(); w.focus(); w.print();
  });
  apply();
})();
</script>"""


def _select(fid, label, values):
    opts = "".join(f'<option value="{_e(v)}">{_e(v)}</option>' for v in values)
    return f'<label>{label}<br><select id="{fid}" class="nfar-filter"><option value="">All</option>{opts}</select></label>'


def render_section(snapshot, view) -> str:
    c = nr.counts(view)
    rng = f"{nr.fmt_date(snapshot['start'])} – {nr.fmt_date(snapshot['end'])}" if snapshot.get("start") else "All dates"
    tiles = "".join(f'<button type="button" class="nfar-tile" data-b="{k}"><b>{c[k]}</b>{_e(lbl)}</button>'
                    for k, lbl in nr.DASHBOARD)
    restricted = sum(1 for v in view if nr.in_bucket(v, "restricted"))
    tiles += f'<button type="button" class="nfar-tile" data-b="restricted"><b>{restricted}</b>Machine guns / destructive devices</button>'
    body = []
    for v in view:
        b = " ".join(k for k in [k for k, _ in nr.DASHBOARD] + ["restricted"] if nr.in_bucket(v, k))
        tags = ""
        if v["nfa_class"] in nr.RESTRICTED_CLASSES:
            tags += ' <span class="nfar-tag">Outside guidance</span>'
        if v["period"].startswith("Before"):
            tags += ' <span class="nfar-tag">Before 10/09/2026</span>'
        detail = "<br>".join(_e(x) for x in [v["class_note"], *v["conflicts"], *v["issues"], *v["evidence"]] if x)
        links = "".join(_link(d["path"], d["label"], d.get("page")) for d in v["docs"])
        links += _link(v["ad_path"], f"A&D p.{v['ad_page']} r.{v['ad_row']}", v["ad_page"])
        body.append(
            f'<tr class="nfar-row" data-b="{b}" data-d="{_e(v["date_iso"])}" data-c="{_e(v["nfa_class"])}" '
            f'data-m="{_e(v["method"])}" data-f="{_e(v["format"])}" data-r="{_e(v["status"])}">'
            f'<td>{_e(nr.fmt_date(v["disposition_date"]) or v["disposition_date"] or "—")}{tags}</td>'
            f'<td>{_e(v["manufacturer"])} {_e(v["model"])}<br>SN {_e(v["serial"])}<br>{_e(v["caliber"])}</td>'
            f'<td>{_e(v["type"])}<br><span class="nfar-note">{_e(v["nfa_class"])}</span></td>'
            f'<td>{_e(v["category_label"])}<br><span class="nfar-note">{_e(v["transaction"])}</span></td>'
            f'<td>{_e(v["format"])}</td><td>{_e(v["method"])}</td>'
            f'<td>{_e(v["documentation"])}<div class="nfar-note">{detail}</div></td>'
            f'<td>{_e(v["status"])}</td><td>{links}</td></tr>')
    rows, rep = [], []
    for v in view:
        r = nr.report_rows([v])
        if r:
            rows.append({"id": v["id"], "v": r[0]})
            rep.append(f'<tr><td><input type="checkbox" class="nfar-pick" value="{_e(v["id"])}" aria-label="Select row"></td>'
                       + "".join(f"<td>{_e(x)}</td>" for x in r[0]) + "</tr>")
    data = json.dumps({"cols": list(nr.REPORT_COLUMNS), "rows": rows}).replace("<", "\\u003c")
    refs = " · ".join(f'<a href="{_e(u)}" target="_blank" rel="noopener">{_e(n)}</a>' for n, u in nr.REFERENCES)
    uniq = lambda key: sorted({v[key] for v in view})
    return (
        f'{_CSS}<div class="card" id="nfa-reconciliation"><h2>NFA Transfer Reconciliation</h2>'
        f'<p class="nfar-note">{_e(nr.PURPOSE)}</p><p class="nfar-note">References: {refs}</p>'
        f'<p class="nfar-note">Audit range: {_e(rng)}. {snapshot.get("outside_range", 0)} NFA record(s) outside this range. '
        'Dealer transfers are excluded from applicable dispositions, review and the report. '
        'This is a snapshot. To record reviews, use <b>NFA Reconciliation</b> on the Bulk Check screen.</p>'
        f'<div class="nfar-grid">{tiles}</div><div class="nfar-bar">'
        '<label>From<br><input type="date" id="nfar-start" class="nfar-filter"></label>'
        '<label>To<br><input type="date" id="nfar-end" class="nfar-filter"></label>'
        + _select("nfar-class", "Firearm type", uniq("nfa_class"))
        + _select("nfar-method", "Documentation method", uniq("method"))
        + _select("nfar-format", "Document format", uniq("format"))
        + _select("nfar-status", "Review status", uniq("status"))
        + '<button type="button" id="nfar-clear">Clear filters</button><span id="nfar-shown"></span></div>'
        '<div style="overflow-x:auto"><table><thead><tr><th>Transfer date</th><th>Firearm</th><th>Type</th>'
        '<th>Category</th><th>Format</th><th>Method</th><th>Documentation</th><th>Review</th><th>Sources</th></tr></thead>'
        f'<tbody>{"".join(body)}</tbody></table></div>'
        f'<h3>Reviewed report ({len(rows)})</h3><div class="nfar-bar">'
        '<button type="button" id="nfar-copy-all">Copy Reviewed Report</button>'
        '<button type="button" id="nfar-copy-sel">Copy selected rows</button>'
        '<button type="button" id="nfar-csv">Export CSV</button>'
        '<button type="button" id="nfar-print">Print report</button><span id="nfar-msg"></span></div>'
        '<table><thead><tr><th></th>' + "".join(f"<th>{_e(x)}</th>" for x in nr.REPORT_COLUMNS)
        + f'</tr></thead><tbody>{"".join(rep)}</tbody></table>'
        f'<script type="application/json" id="nfar-data">{data}</script>{_JS}</div>\n')
