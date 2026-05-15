/* Day 13. mgmt. management accounts pack front-end. */

(() => {
  'use strict';

  const CSRF_COOKIE = 'csrf_token';
  function getCookie(name) {
    return document.cookie.split(';').map(s => s.trim()).find(s => s.startsWith(name + '='))?.slice(name.length + 1);
  }
  function csrfHeaders(extra = {}) {
    return { 'X-CSRF-Token': getCookie(CSRF_COOKIE) || '', ...extra };
  }

  const $ = (id) => document.getElementById(id);
  let lastRunId = null;
  let pendingSample = null;
  let pendingFile = null;
  let pendingPriorSample = null;
  let pendingPriorFile = null;

  // ---- Sample chips -----------------------------------------------
  document.querySelectorAll('[data-sample]').forEach(b => {
    b.addEventListener('click', () => {
      pendingSample = b.dataset.sample;
      pendingFile = null;
      $('upload-name').textContent = 'none chosen';
      document.querySelectorAll('[data-sample]').forEach(x => x.classList.remove('active'));
      b.classList.add('active');
      $('run-status').textContent = `Selected sample: ${b.dataset.sample}. Press 'Build pack' to run.`;
    });
  });

  // ---- File upload ------------------------------------------------
  $('f-upload').addEventListener('change', (e) => {
    const f = e.target.files[0];
    if (f) {
      pendingFile = f;
      pendingSample = null;
      $('upload-name').textContent = f.name;
      document.querySelectorAll('[data-sample]').forEach(x => x.classList.remove('active'));
      $('run-status').textContent = `File chosen: ${f.name}. Press 'Build pack' to run.`;
    }
  });

  // ---- Prior-year sample chips + upload ---------------------------
  document.querySelectorAll('[data-prior-sample]').forEach(b => {
    b.addEventListener('click', () => {
      pendingPriorSample = b.dataset.priorSample;
      pendingPriorFile = null;
      $('upload-prior-name').textContent = 'none chosen';
      document.querySelectorAll('[data-prior-sample]').forEach(x => x.classList.remove('active'));
      b.classList.add('active');
      $('run-status').textContent = `Prior-year selected: ${b.dataset.priorSample}. Pick a current-year input + press 'Compare years'.`;
    });
  });
  $('f-upload-prior').addEventListener('change', (e) => {
    const f = e.target.files[0];
    if (f) {
      pendingPriorFile = f;
      pendingPriorSample = null;
      $('upload-prior-name').textContent = f.name;
      document.querySelectorAll('[data-prior-sample]').forEach(x => x.classList.remove('active'));
      $('run-status').textContent = `Prior-year file chosen: ${f.name}.`;
    }
  });

  // ---- Tab switching ----------------------------------------------
  document.querySelectorAll('.tab').forEach(t => {
    t.addEventListener('click', () => {
      const id = t.dataset.tab;
      document.querySelectorAll('.tab').forEach(x => x.classList.toggle('active', x === t));
      document.querySelectorAll('.tab-panel').forEach(p => {
        p.hidden = p.dataset.tabPanel !== id;
      });
    });
  });

  // ---- Submit -----------------------------------------------------
  $('run-btn').addEventListener('click', async () => {
    if (!pendingSample && !pendingFile) {
      $('run-status').textContent = 'Pick a sample or upload a workbook first.';
      return;
    }
    const btn = $('run-btn'); btn.disabled = true;
    $('run-status').textContent = 'Building pack...';
    try {
      let res;
      if (pendingFile) {
        const fd = new FormData();
        fd.append('workbook', pendingFile);
        if ($('f-skip-ai').checked) fd.append('skip_ai', '1');
        res = await fetch('/api/analyse', {
          method: 'POST', headers: csrfHeaders(), body: fd,
        });
      } else {
        res = await fetch('/api/analyse', {
          method: 'POST',
          headers: csrfHeaders({ 'Content-Type': 'application/json' }),
          body: JSON.stringify({
            sample: pendingSample,
            skip_ai: $('f-skip-ai').checked,
          }),
        });
      }
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
      lastRunId = data.run_id;
      $('run-id-pill').hidden = false;
      $('run-id-val').textContent = data.run_id.slice(0, 8);
      render(data);
      const cs = data.commentary || {};
      $('run-status').textContent =
        `Done in ${data.elapsed_ms} ms. Commentary source: ${cs.source || 'fallback'}` +
        (cs.cost_usd ? `, $${cs.cost_usd.toFixed(6)}` : '');
    } catch (err) {
      $('run-status').textContent = `Error: ${err.message}`;
    } finally {
      btn.disabled = false;
    }
  });

  // ---- Render -----------------------------------------------------
  function ccyOf(d) {
    return (d.metadata && d.metadata.currency) || 'GBP';
  }
  function symOf(c) {
    return c === 'USD' ? '$' : c === 'EUR' ? 'EUR ' : 'GBP ';
  }
  function fmtMoney(v, ccy, dp = 0) {
    if (v == null || !Number.isFinite(v)) return '--';
    const sign = v < 0 ? '-' : '';
    return sign + symOf(ccy) + Math.abs(v).toLocaleString('en-US', {
      minimumFractionDigits: dp, maximumFractionDigits: dp,
    });
  }
  function fmtPct(v, dp = 1) {
    if (v == null || !Number.isFinite(v)) return '--';
    return (v * 100).toFixed(dp) + '%';
  }
  function fmtRatio(v, dp = 2) {
    if (v == null || !Number.isFinite(v)) return '--';
    return v.toFixed(dp);
  }
  function escapeHtml(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
    }[c]));
  }

  function render(d) {
    $('empty-state').hidden = true;
    $('result').hidden = false;

    const m = d.metadata || {};
    const ccy = ccyOf(d);
    $('rl-company').textContent = m.company || '--';
    $('rl-period').textContent = m.period_label || m.period || '--';
    $('rl-currency').textContent = m.currency || '--';
    $('rl-fiscal').textContent = m.fiscal_year || '--';

    // Headline ribbon
    const h = (d.pl && d.pl.headline) || {};
    const cf = d.cf || {};
    $('hr-revenue').textContent = fmtMoney(h.revenue, ccy);
    $('hr-ebitda').textContent  = fmtMoney(h.ebitda, ccy);
    $('hr-net').textContent     = fmtMoney(h.net_income, ccy);
    $('hr-cash').textContent    = fmtMoney(cf.closing_cash_balance_sheet, ccy);
    setDelta('hr-revenue-delta', h.revenue - h.revenue_pm,
             h.revenue_pm ? (h.revenue - h.revenue_pm) / Math.abs(h.revenue_pm) : null,
             ccy);
    setDelta('hr-ebitda-delta', h.ebitda - h.ebitda_pm,
             h.ebitda_pm ? (h.ebitda - h.ebitda_pm) / Math.abs(h.ebitda_pm) : null,
             ccy);
    setDelta('hr-net-delta', h.net_income - h.net_income_pm,
             h.net_income_pm ? (h.net_income - h.net_income_pm) / Math.abs(h.net_income_pm) : null,
             ccy);
    setDelta('hr-cash-delta',
             cf.closing_cash_balance_sheet - cf.opening_cash,
             cf.opening_cash
               ? (cf.closing_cash_balance_sheet - cf.opening_cash) / Math.abs(cf.opening_cash)
               : null, ccy);

    // Summary tab: chart imgs
    if (d.charts) {
      if (d.charts.revenue_trend) $('fig-trend').src = d.charts.revenue_trend + '?t=' + Date.now();
      if (d.charts.dept_contribution) $('fig-dept').src = d.charts.dept_contribution + '?t=' + Date.now();
      if (d.charts.kpi_rag) $('fig-kpi').src = d.charts.kpi_rag + '?t=' + Date.now();
    }

    // P&L headline
    const headlineRows = [
      { label: 'Revenue',      cur: h.revenue,      pm: h.revenue_pm,      bud: h.revenue_budget },
      { label: 'Direct costs', cur: h.direct_costs, pm: null, bud: null },
      { label: 'Gross profit', cur: h.gross_profit, pm: null, bud: null, sub: true },
      { label: 'Overheads',    cur: h.overheads,    pm: null, bud: null },
      { label: 'EBITDA',       cur: h.ebitda,       pm: h.ebitda_pm,       bud: h.ebitda_budget, sub: true },
      { label: 'Depreciation', cur: h.depreciation, pm: null, bud: null },
      { label: 'EBIT',         cur: h.ebit,         pm: null, bud: null, sub: true },
      { label: 'Interest',     cur: h.interest,     pm: null, bud: null },
      { label: 'PBT',          cur: h.pbt,          pm: null, bud: null, sub: true },
      { label: 'Tax',          cur: h.tax,          pm: null, bud: null },
      { label: 'Net income',   cur: h.net_income,   pm: h.net_income_pm,   bud: h.net_income_budget, total: true },
    ];
    $('pl-headline-tbody').innerHTML = headlineRows.map(r => {
      const cls = r.total ? 'total' : (r.sub ? 'subtotal' : '');
      const varPm = (r.cur != null && r.pm != null) ? r.cur - r.pm : null;
      const varBud = (r.cur != null && r.bud != null) ? r.cur - r.bud : null;
      return `<tr class="${cls}">
        <td>${escapeHtml(r.label)}</td>
        <td class="num">${fmtMoney(r.cur, ccy)}</td>
        <td class="num">${r.pm == null ? '' : fmtMoney(r.pm, ccy)}</td>
        <td class="num">${r.bud == null ? '' : fmtMoney(r.bud, ccy)}</td>
        <td class="num ${varPm != null && varPm < 0 ? 'neg' : ''}">${varPm == null ? '' : fmtMoney(varPm, ccy)}</td>
        <td class="num ${varBud != null && varBud < 0 ? 'neg' : ''}">${varBud == null ? '' : fmtMoney(varBud, ccy)}</td>
      </tr>`;
    }).join('');

    // Department cards
    const deps = (d.pl && d.pl.departments) || [];
    $('dept-grid').innerHTML = deps.map((dp, i) => `
      <div class="dept-card ${i === 0 ? 'lead' : ''}">
        <div class="dname">${escapeHtml(dp.department)}</div>
        <div class="drev">${fmtMoney(dp.revenue, ccy)}</div>
        <div class="dcontrib">Contribution ${fmtMoney(dp.contribution, ccy)} / margin ${fmtPct(dp.contribution_margin)}</div>
      </div>
    `).join('');

    // Balance sheet
    const bs = d.bs || {};
    const bsCheck = $('bs-check');
    if (bs.is_balanced) {
      bsCheck.textContent = 'Balance sheet balanced';
      bsCheck.className = 'bs-check balanced';
    } else {
      bsCheck.textContent = 'Balance sheet broken / diff ' + fmtMoney(bs.balance_diff, ccy);
      bsCheck.className = 'bs-check broken';
    }

    const bsRows = [
      ...categoryRows(bs.lines || [], 'current_asset',          'Current assets'),
      subtotalRow('Total current assets',  bs.current_assets,      bs.current_assets_pm),
      ...categoryRows(bs.lines || [], 'non_current_asset',      'Non-current assets'),
      subtotalRow('Total non-current assets', bs.non_current_assets, bs.non_current_assets_pm),
      totalRow('TOTAL ASSETS', bs.total_assets, bs.total_assets_pm),
      ...categoryRows(bs.lines || [], 'current_liability',      'Current liabilities'),
      subtotalRow('Total current liabilities', bs.current_liabilities, null),
      ...categoryRows(bs.lines || [], 'non_current_liability',  'Non-current liabilities'),
      subtotalRow('Total non-current liabilities', bs.non_current_liabilities, null),
      totalRow('TOTAL LIABILITIES', bs.total_liabilities, bs.total_liabilities_pm),
      ...categoryRows(bs.lines || [], 'equity',                 'Equity'),
      subtotalRow('Total equity', bs.equity, bs.equity_pm),
      totalRow('EQUITY + LIABILITIES', bs.total_equity_and_liabilities, null),
    ];
    $('bs-tbody').innerHTML = bsRows.map(r => {
      const cls = r._cls || '';
      const v = (r.cur != null && r.pm != null) ? r.cur - r.pm : null;
      return `<tr class="${cls}">
        <td>${escapeHtml(r.label)}</td>
        <td class="num">${fmtMoney(r.cur, ccy)}</td>
        <td class="num">${r.pm == null ? '' : fmtMoney(r.pm, ccy)}</td>
        <td class="num ${v != null && v < 0 ? 'neg' : ''}">${v == null ? '' : fmtMoney(v, ccy)}</td>
      </tr>`;
    }).join('');

    function categoryRows(lines, cat, header) {
      const sub = lines.filter(ln => ln.category === cat);
      if (!sub.length) return [];
      const out = [{ label: header, cur: '', pm: '', _cls: 'subtotal' }];
      for (const ln of sub) {
        out.push({
          label: '  ' + ln.name,
          cur: ln.current_amount,
          pm: ln.prior_month_amount,
        });
      }
      return out;
    }
    function subtotalRow(label, cur, pm) {
      return { label, cur, pm, _cls: 'subtotal' };
    }
    function totalRow(label, cur, pm) {
      return { label, cur, pm, _cls: 'total' };
    }

    // Cash flow
    $('cf-tbody').innerHTML = (d.cf.lines || []).map(ln => {
      const isTotal = (ln.label || '').includes('CASH FLOW') || (ln.label || '').toUpperCase().startsWith('NET CHANGE');
      return `<tr class="${isTotal ? 'subtotal' : ''}">
        <td>${escapeHtml((ln.section || '').toUpperCase())}</td>
        <td>${escapeHtml(ln.label)}</td>
        <td class="num ${ln.amount < 0 ? 'neg' : ''}">${fmtMoney(ln.amount, ccy)}</td>
      </tr>`;
    }).join('');

    // KPI
    const kpis = (d.kpis && d.kpis.kpis) || [];
    $('kpi-tbody').innerHTML = kpis.map(k => {
      const valStr = k.unit === 'currency'
        ? fmtMoney(k.value, ccy)
        : k.unit === 'percent'
          ? fmtPct(k.value)
          : k.unit === 'ratio'
            ? fmtRatio(k.value)
            : (k.value == null ? '--' : k.value);
      const compStr = k.unit === 'currency'
        ? fmtMoney(k.comparator_value, ccy)
        : k.unit === 'percent'
          ? fmtPct(k.comparator_value)
          : k.unit === 'ratio'
            ? fmtRatio(k.comparator_value)
            : (k.comparator_value == null ? '--' : k.comparator_value);
      const dStr = k.unit === 'currency'
        ? (k.delta == null ? '' : fmtMoney(k.delta, ccy))
        : (k.delta_pct == null ? '' : fmtPct(k.delta_pct));
      return `<tr>
        <td>${escapeHtml(k.label)}</td>
        <td class="num">${valStr}</td>
        <td>${escapeHtml(k.comparator_label || '')}</td>
        <td class="num">${compStr}</td>
        <td class="num">${dStr}</td>
        <td><span class="rag-pill ${k.rag || 'neutral'}">${(k.rag || 'neutral').toUpperCase()}</span></td>
      </tr>`;
    }).join('');

    // Commentary
    const com = d.commentary || {};
    $('cm-headline').textContent = com.headline || '--';
    $('cm-summary').textContent = com.executive_summary || '--';
    $('cm-pos').innerHTML = (com.positive_drivers || []).map(s => `<li>${escapeHtml(s)}</li>`).join('');
    $('cm-neg').innerHTML = (com.negative_drivers || []).map(s => `<li>${escapeHtml(s)}</li>`).join('');
    $('cm-actions').innerHTML = (com.actions || []).map(s => `<li>${escapeHtml(s)}</li>`).join('');
    $('cm-forward').textContent = com.forward_view || '--';
    $('cm-meta').textContent = [
      com.source ? `source ${com.source}` : '',
      com.model ? `model ${com.model}` : '',
      com.latency_ms ? `${com.latency_ms} ms` : '',
      com.cost_usd != null ? `$${com.cost_usd.toFixed(6)}` : '',
    ].filter(Boolean).join(' / ');

    // Reset download links
    ['dl-xlsx', 'dl-pl', 'dl-bs', 'dl-cf', 'dl-kpi'].forEach(id => {
      const a = $(id); a.hidden = true; a.removeAttribute('href');
    });
  }

  function setDelta(elemId, delta, pct, ccy) {
    const el = $(elemId);
    if (delta == null || !Number.isFinite(delta)) { el.textContent = '--'; el.className = 'delta'; return; }
    const sign = delta >= 0 ? '+' : '-';
    const cls = delta >= 0 ? 'up' : 'down';
    const pctStr = pct != null ? ` (${(pct * 100).toFixed(1)}%)` : '';
    el.textContent = `${sign}${ccy === 'USD' ? '$' : ccy === 'EUR' ? 'EUR ' : 'GBP '}${Math.abs(delta).toLocaleString('en-US', {maximumFractionDigits: 0})}${pctStr}`;
    el.className = 'delta ' + cls;
  }

  // ---- Export ----------------------------------------------------
  $('export-btn').addEventListener('click', async () => {
    if (!lastRunId) { $('run-status').textContent = 'Build a pack first.'; return; }
    const btn = $('export-btn'); btn.disabled = true;
    try {
      const fd = new FormData(); fd.append('run_id', lastRunId);
      const res = await fetch('/api/export', {
        method: 'POST', headers: csrfHeaders(), body: fd,
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
      setDl($('dl-xlsx'),  data.xlsx,   'Workbook');
      setDl($('dl-pl'),    data.pl_csv, 'P&L CSV');
      setDl($('dl-bs'),    data.bs_csv, 'Balance CSV');
      setDl($('dl-cf'),    data.cf_csv, 'Cash flow CSV');
      setDl($('dl-kpi'),   data.kpi_csv,'KPI CSV');
    } catch (err) {
      $('run-status').textContent = `Export error: ${err.message}`;
    } finally {
      btn.disabled = false;
    }
  });
  function setDl(a, fname, label) {
    if (!fname) { a.hidden = true; return; }
    a.hidden = false;
    a.href = `/api/download/${encodeURIComponent(fname)}`;
    a.textContent = label;
    a.download = fname;
  }

  // ---- Year-over-year compare -------------------------------------
  $('compare-btn').addEventListener('click', async () => {
    const haveCurrent = pendingFile || pendingSample;
    const havePrior = pendingPriorFile || pendingPriorSample;
    if (!haveCurrent || !havePrior) {
      $('run-status').textContent = 'Pick BOTH a current-year input AND a prior-year input first.';
      return;
    }
    const btn = $('compare-btn'); btn.disabled = true;
    $('run-status').textContent = 'Comparing two trial balances...';
    try {
      let res;
      if (pendingFile || pendingPriorFile) {
        // Multipart: at least one side is an upload. Use both samples or
        // both files; mixing is not supported by /api/compare multipart.
        // If one is a sample, fetch its tb JSON first.
        if ((pendingFile && pendingPriorFile)) {
          const fd = new FormData();
          fd.append('workbook', pendingFile);
          fd.append('workbook_prior', pendingPriorFile);
          if ($('f-skip-ai').checked) fd.append('skip_ai', '1');
          res = await fetch('/api/compare', { method: 'POST', headers: csrfHeaders(), body: fd });
        } else {
          // Mixed mode: build a JSON body with a TB from each side.
          const cur = pendingFile ? await readTbFromUpload(pendingFile) : null;
          const pri = pendingPriorFile ? await readTbFromUpload(pendingPriorFile) : null;
          const body = {
            current_sample: pendingSample || '',
            prior_sample: pendingPriorSample || '',
            current_tb: cur, prior_tb: pri,
            skip_ai: $('f-skip-ai').checked,
          };
          res = await fetch('/api/compare', {
            method: 'POST',
            headers: csrfHeaders({ 'Content-Type': 'application/json' }),
            body: JSON.stringify(body),
          });
        }
      } else {
        // Both samples
        res = await fetch('/api/compare', {
          method: 'POST',
          headers: csrfHeaders({ 'Content-Type': 'application/json' }),
          body: JSON.stringify({
            current_sample: pendingSample,
            prior_sample: pendingPriorSample,
            skip_ai: $('f-skip-ai').checked,
          }),
        });
      }
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
      lastRunId = data.run_id;
      $('run-id-pill').hidden = false;
      $('run-id-val').textContent = data.run_id.slice(0, 8);
      renderYoY(data);
      const cs = data.commentary || {};
      $('run-status').textContent =
        `YoY comparison done in ${data.elapsed_ms} ms. Source: ${cs.source || 'fallback'}` +
        (cs.cost_usd ? `, $${cs.cost_usd.toFixed(6)}` : '');
    } catch (err) {
      $('run-status').textContent = `Compare error: ${err.message}`;
    } finally {
      btn.disabled = false;
    }
  });

  async function readTbFromUpload(file) {
    // Upload the file via /api/analyse multipart but with a side-effect-free
    // intent: we just want the parsed tb dict back. Easier path: post the
    // file to /api/analyse, which returns a full result; pluck the tb.
    const fd = new FormData();
    fd.append('workbook', file);
    fd.append('skip_ai', '1');
    const r = await fetch('/api/analyse', { method: 'POST', headers: csrfHeaders(), body: fd });
    const j = await r.json();
    if (!r.ok) throw new Error(j.error || `HTTP ${r.status}`);
    return j.tb;
  }

  function renderYoY(data) {
    $('empty-state').hidden = true;
    $('result').hidden = false;
    $('tab-yoy').hidden = false;
    // Switch active tab to YoY automatically
    document.querySelectorAll('.tab').forEach(x => x.classList.toggle('active', x.dataset.tab === 'yoy'));
    document.querySelectorAll('.tab-panel').forEach(p => {
      p.hidden = p.dataset.tabPanel !== 'yoy';
    });

    const yoy = data.yoy || {};
    const ccy = (yoy.metadata_curr && yoy.metadata_curr.currency) || 'GBP';
    const periodCurr = (yoy.metadata_curr && (yoy.metadata_curr.period_label || yoy.metadata_curr.period)) || 'current';
    const periodPrior = (yoy.metadata_prior && (yoy.metadata_prior.period_label || yoy.metadata_prior.period)) || 'prior';

    // Top runline (period pill)
    $('yoy-period-pill').textContent =
      `${(yoy.metadata_curr && yoy.metadata_curr.company) || 'Company'}  /  ${periodPrior}  ->  ${periodCurr}`;
    $('yoy-stand').textContent = `Comparing ${periodCurr} (current) to ${periodPrior} (prior year).`;

    // Chart
    if (data.charts && data.charts.yoy_trend) {
      $('fig-yoy').src = data.charts.yoy_trend + '?t=' + Date.now();
    }

    // Headline movement
    const h = yoy.headline || {};
    const hRows = [
      { label: 'Revenue',      curr: h.revenue_curr,      prior: h.revenue_prior,      delta: h.revenue_delta,      pct: h.revenue_pct },
      { label: 'Gross profit', curr: h.gross_profit_curr, prior: h.gross_profit_prior, delta: h.gross_profit_delta, pct: h.gross_profit_pct },
      { label: 'EBITDA',       curr: h.ebitda_curr,       prior: h.ebitda_prior,       delta: h.ebitda_delta,       pct: h.ebitda_pct },
      { label: 'Net income',   curr: h.net_income_curr,   prior: h.net_income_prior,   delta: h.net_income_delta,   pct: h.net_income_pct, total: true },
      { label: 'Gross margin', curr: pctVal(h.gross_margin_curr), prior: pctVal(h.gross_margin_prior),
        delta: pctVal(h.gross_margin_delta_pp), pct: null, _isMargin: true },
      { label: 'EBITDA margin', curr: pctVal(h.ebitda_margin_curr), prior: pctVal(h.ebitda_margin_prior),
        delta: pctVal(h.ebitda_margin_delta_pp), pct: null, _isMargin: true },
      { label: 'Net margin',    curr: pctVal(h.net_margin_curr), prior: pctVal(h.net_margin_prior),
        delta: pctVal(h.net_margin_delta_pp), pct: null, _isMargin: true },
    ];
    $('yoy-headline-tbody').innerHTML = hRows.map(r => {
      const cls = r.total ? 'total' : '';
      const isPct = r._isMargin;
      const fmtCell = (v) => v == null ? '' : (isPct ? v : fmtMoney(v, ccy));
      const deltaStr = r.delta == null ? '' : (isPct
        ? ((r.delta * 100).toFixed(2) + ' pp')
        : fmtMoney(r.delta, ccy));
      const pctStr = r.pct == null ? '' : ((r.pct * 100).toFixed(1) + '%');
      const negC = r.delta != null && r.delta < 0 ? 'neg' : '';
      const negP = r.pct != null && r.pct < 0 ? 'neg' : '';
      return `<tr class="${cls}">
        <td>${escapeHtml(r.label)}</td>
        <td class="num">${fmtCell(r.curr)}</td>
        <td class="num">${fmtCell(r.prior)}</td>
        <td class="num ${negC}">${deltaStr}</td>
        <td class="num ${negP}">${pctStr}</td>
      </tr>`;
    }).join('');

    function pctVal(v) {
      if (v == null || !Number.isFinite(v)) return null;
      return v;   // we keep it as a fraction; display logic does *100
    }

    // KPI YoY
    const kpiHTML = (yoy.kpis || []).map(k => {
      const valStr = k.unit === 'currency'
        ? fmtMoney(k.value_curr, ccy)
        : k.unit === 'percent' ? fmtPct(k.value_curr)
        : k.unit === 'ratio' ? fmtRatio(k.value_curr)
        : (k.value_curr == null ? '--' : k.value_curr);
      const priorStr = k.unit === 'currency'
        ? fmtMoney(k.value_prior, ccy)
        : k.unit === 'percent' ? fmtPct(k.value_prior)
        : k.unit === 'ratio' ? fmtRatio(k.value_prior)
        : (k.value_prior == null ? '--' : k.value_prior);
      const dStr = k.unit === 'currency'
        ? (k.delta == null ? '' : fmtMoney(k.delta, ccy))
        : (k.delta_pct == null ? '' : (k.delta_pct * 100).toFixed(1) + '%');
      return `<tr>
        <td>${escapeHtml(k.label)}</td>
        <td class="num">${valStr}</td>
        <td class="num">${priorStr}</td>
        <td class="num">${dStr}</td>
        <td><span class="rag-pill ${k.rag || 'neutral'}">${(k.rag || 'neutral').toUpperCase()}</span></td>
      </tr>`;
    }).join('');
    $('yoy-kpi-tbody').innerHTML = kpiHTML;

    // Departments
    $('yoy-dept-tbody').innerHTML = (yoy.departments || []).map(d => {
      const negR = d.revenue_delta < 0 ? 'neg' : '';
      const negC = d.contribution_delta < 0 ? 'neg' : '';
      const pctStr = d.revenue_pct == null ? '' : ` (${(d.revenue_pct * 100).toFixed(1)}%)`;
      return `<tr>
        <td>${escapeHtml(d.department)}</td>
        <td class="num">${fmtMoney(d.revenue_curr, ccy)}</td>
        <td class="num">${fmtMoney(d.revenue_prior, ccy)}</td>
        <td class="num ${negR}">${fmtMoney(d.revenue_delta, ccy)}${pctStr}</td>
        <td class="num ${negC}">${fmtMoney(d.contribution_delta, ccy)}</td>
      </tr>`;
    }).join('');

    // Commentary
    const com = data.commentary || {};
    $('yoy-cm-headline').textContent = com.headline || '--';
    $('yoy-cm-summary').textContent = com.executive_summary || '--';
    $('yoy-cm-traj').innerHTML = (com.trajectory_notes || []).map(s => `<li>${escapeHtml(s)}</li>`).join('');
    $('yoy-cm-watch').innerHTML = (com.watch_points || []).map(s => `<li>${escapeHtml(s)}</li>`).join('');
    $('yoy-cm-actions').innerHTML = (com.actions || []).map(s => `<li>${escapeHtml(s)}</li>`).join('');
    $('yoy-cm-meta').textContent = [
      com.source ? `source ${com.source}` : '',
      com.model ? `model ${com.model}` : '',
      com.latency_ms ? `${com.latency_ms} ms` : '',
      com.cost_usd != null ? `$${com.cost_usd.toFixed(6)}` : '',
    ].filter(Boolean).join(' / ');

    $('yoy-warnings').textContent = (yoy.warnings || []).join(' / ');
  }
})();
