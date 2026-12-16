"""인재관 9to10 v2 화면 스타일(학습NAVI와 같은 계열, 앱은 따로).

라이트 본문 + 짙은 남색 카드 + 금색 포인트. 입력 칸은 짙은 바탕/흰 글자로
어느 테마에서도 글자가 사라지지 않게 한다.
"""

from __future__ import annotations

CSS = """
.stApp{background:#f4f7fc;color:#16213a}
[data-testid="stHeader"],[data-testid="stToolbar"]{display:none!important}
.block-container{padding-top:1.4rem;padding-bottom:2.4rem;max-width:1400px}
[data-testid="stAppViewContainer"] h1,[data-testid="stAppViewContainer"] h2,
[data-testid="stAppViewContainer"] h3,[data-testid="stAppViewContainer"] h4,
[data-testid="stAppViewContainer"] p,[data-testid="stAppViewContainer"] label{color:#16213a}
[data-testid="stMetricLabel"] p{color:#475569!important}
[data-testid="stMetricValue"]{color:#0f172a!important}

/* 상단 머리 */
.hero{background:linear-gradient(120deg,#0f172a 0%,#1e293b 60%,#334155 100%);color:#fff;
  padding:18px 22px;border-radius:14px;display:flex;align-items:center;justify-content:space-between;
  gap:18px;box-shadow:0 8px 24px rgba(15,23,42,.18)}
.hero h2{color:#fff!important;margin:2px 0 4px!important;padding:0!important;font-size:24px;letter-spacing:-.3px;line-height:1.25}
.hero-kicker{font-size:11px;line-height:1.5;letter-spacing:2.4px;color:#fbbf24!important;font-weight:800;margin:0!important}
.hero-sub{font-size:13px;line-height:1.4;color:#cbd5e1!important;margin:0!important}
.hero-right{text-align:right;color:#f8fafc!important;font-size:12px;line-height:1.5}
.hero-right b{color:#fbbf24!important;font-size:20px}

/* 로그인 */
.login-hero{background:linear-gradient(135deg,#0f172a,#1e2a44);border-radius:16px;color:#fff;
  padding:26px 22px;margin-bottom:14px;text-align:center;word-break:keep-all}
/* Streamlit은 제목 글자 뒤에 '제목 링크' 아이콘(헤더 앵커)을 인라인으로 붙인다.
   그러면 마지막 줄이 아이콘 폭까지 포함해 가운데 맞춰져 글자가 왼쪽으로 밀린다.
   히어로 배너 안에서는 그 아이콘을 감춰 두 줄 모두 글자만으로 정중앙에 놓는다. */
.login-hero [data-testid="stHeaderActionElements"],
.login-hero h2 a[href^="#"],
.hero [data-testid="stHeaderActionElements"],
.hero h2 a[href^="#"]{display:none!important}
/* 제목·안내는 두 줄을 <br>로 직접 정한다. keep-all이라 낱말 중간에서 꺾이지 않는다 */
.login-hero h2{color:#fff!important;margin:6px 0 6px;font-size:26px;line-height:1.3;
  letter-spacing:-.4px;word-break:keep-all;overflow-wrap:normal;text-align:center}
.lh-kicker{font-size:11px;letter-spacing:3px;color:#fbbf24!important;font-weight:800;text-align:center}
.lh-sub{font-size:13px;color:#cbd5e1!important;line-height:1.65;word-break:keep-all;text-align:center}

/* 카드·섹션 */
.panel{background:#fff;border:1px solid #dde5f1;border-radius:13px;padding:14px 16px;
  box-shadow:0 3px 14px rgba(15,23,42,.05)}
.section-title{border-left:5px solid #f59e0b;padding-left:10px;margin:18px 0 8px;color:#0f172a!important;
  font-size:18px;font-weight:800}
.hint{background:#eef4ff;border:1px solid #cddcf7;border-radius:10px;padding:9px 12px;
  font-size:13px;color:#1e3a8a!important}
.warn{background:#fff7ed;border:1px solid #fed7aa;border-radius:10px;padding:9px 12px;
  font-size:13px;color:#9a3412!important}
.empty-note{font-size:12px;color:#94a3b8!important;padding:8px 0;text-align:center}

/* 안내(시작·마감·지각) */
.notice{display:flex;flex-wrap:wrap;gap:8px;align-items:baseline;border-radius:11px;
  padding:10px 14px;margin:6px 0;border:1px solid;font-size:13px}
.notice b{font-size:14px;font-weight:900}
.notice span{font-size:12px}
.n-late{background:#fff1e6;border-color:#fdba74;color:#9a3412!important}
.n-late b{color:#c2410c!important}
.n-ok{background:#ecfdf5;border-color:#a7f3d0;color:#065f46!important}
.n-ok b{color:#047857!important}
.n-info{background:#eef4ff;border-color:#cddcf7;color:#1e3a8a!important}
.n-info b{color:#1d4ed8!important}

/* 오늘 시간표 알약 */
.pills{display:flex;gap:5px;flex-wrap:wrap;margin:8px 0 4px}
.pill{font-size:10.5px;padding:3px 8px;border-radius:999px;font-weight:800;background:#eef2f8;
  color:#334155!important}
.pill-act-self{background:#e8f0fe;color:#1e40af!important}
.pill-act-duty{background:#fde8e8;color:#991b1b!important}
.pill-act-class{background:#dbeafe;color:#1e40af!important}
.pill-act-sci{background:#fef3c7;color:#92400e!important}
.pill-act-mock{background:#ede9fe;color:#5b21b6!important}
.pill-act-home{background:#e2e8f0;color:#334155!important}

/* 배지 */
.badge{display:inline-block;font-size:11px;font-weight:800;padding:2px 8px;border-radius:999px;
  background:#e0f2fe;color:#075985;margin-left:6px}
.badge-warn{background:#fef3c7;color:#92400e}
.mode{display:inline-block;font-size:10px;font-weight:900;padding:1px 6px;border-radius:999px;
  margin-left:5px;vertical-align:middle}
.m-duty{background:#fee2e2;color:#991b1b}
.m-opt{background:#e0f2fe;color:#075985}

/* 병 */
.bottle-row{display:flex;flex-wrap:wrap;gap:10px;justify-content:center;margin:6px 0 4px}
.bottle-card{flex:1 1 128px;max-width:190px;min-width:112px;background:#0b1526;border:1px solid #24344d;
  border-radius:14px;padding:10px 8px 9px;text-align:center;box-shadow:0 6px 18px rgba(15,23,42,.14)}
.bottle-name{font-size:13px;font-weight:800;color:#f8fafc!important;margin-bottom:1px;
  white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.bottle-sub{font-size:10px;color:#94a3b8!important;margin-bottom:3px}
.btl{width:86px;margin:4px auto 0;position:relative}
.btl-cap{width:32px;height:7px;margin:0 auto;background:#dbe4f2;border-radius:3px 3px 1px 1px;opacity:.85}
.btl-neck{width:26px;height:20px;margin:0 auto;border:3px solid #b9c7dd;border-bottom:none;
  border-radius:7px 7px 0 0;background:rgba(11,21,38,.7)}
.btl-body{position:relative;height:132px;border:3px solid #b9c7dd;border-radius:12px 12px 20px 20px;
  background:linear-gradient(180deg,rgba(11,21,38,.9),rgba(15,26,44,.62));overflow:hidden;
  box-shadow:inset 0 0 10px rgba(255,255,255,.07)}
.btl-body:after{content:"";position:absolute;inset:0;pointer-events:none;
  background:repeating-linear-gradient(180deg,transparent 0 31px,rgba(255,255,255,.09) 31px 32px)}
.btl-water{position:absolute;left:0;right:0;bottom:0;
  background:linear-gradient(180deg,var(--accent,#4f83ff) 0%,var(--accent,#4f83ff) 82%,
  rgba(255,255,255,.55) 100%)}
.btl-water:before{content:"";position:absolute;top:-5px;left:-3px;right:-3px;height:10px;
  border-radius:50%;background:var(--accent,#4f83ff);opacity:.95}
.btl-shine{position:absolute;left:9px;top:9px;width:8px;height:58%;border-radius:8px;
  background:linear-gradient(180deg,rgba(255,255,255,.5),rgba(255,255,255,0));transform:rotate(6deg)}
.bottle-pct{font-size:22px;font-weight:900;color:var(--accent,#fbbf24)!important;line-height:1.1;margin-top:2px}
.bottle-caption{font-size:10px;color:#cbd5e1!important;margin-top:2px}
.bottle-tail{font-size:10px;margin-top:2px;color:#94a3b8!important}
.bottle-tail .ok,.ok{color:#34d399!important;font-weight:800}
.bottle-tail .rest,.rest{color:#cbd5e1!important}
.bottle-badge{display:inline-block;margin-top:5px;font-size:10px;font-weight:900;padding:2px 7px;
  border-radius:999px}
.b-ok{background:#1e3a5f;color:#93c5fd}
.b-watch{background:#78350f;color:#fde68a}
.b-warn{background:#7f1d1d;color:#fecaca}
.b-paused{background:#3730a3;color:#c7d2fe}
.b-done{background:#064e3b;color:#a7f3d0}

/* 🔥 연속 정시 · 📝 1줄 메모 */
.habit-row{display:flex;gap:10px;align-items:stretch;margin:8px 0 2px}
.streak-card{display:flex;flex:0 0 250px;align-items:center;gap:10px;background:#0b1526;
  border:1px solid #24344d;border-radius:14px;padding:12px 14px;
  box-shadow:0 6px 18px rgba(15,23,42,.14)}
.habit-row .memo-card{flex:1 1 auto}
.streak-card.s-on{border-color:#b45309;background:linear-gradient(120deg,#1c1206,#0b1526 70%)}
.streak-flame{font-size:28px;line-height:1}
.streak-days{font-size:17px;font-weight:900;color:#fbbf24!important;letter-spacing:-.3px;line-height:1.2}
.streak-card.s-off .streak-days{color:#cbd5e1!important}
.streak-sub{font-size:11px;color:#cbd5e1!important;margin-top:3px;line-height:1.35}
.memo-card{background:#fffbeb;border:1px solid #fcd34d;border-left:5px solid #f59e0b;
  border-radius:12px;padding:11px 14px;height:100%}
.memo-card.memo-empty{background:#f8fafc;border-color:#e2e8f0;border-left-color:#cbd5e1}
.memo-kicker{font-size:11px;font-weight:900;letter-spacing:.4px;color:#b45309!important}
.memo-card.memo-empty .memo-kicker{color:#64748b!important}
.memo-text{font-size:14px;font-weight:800;color:#1f2937!important;margin-top:4px;line-height:1.4}
.memo-card.memo-empty .memo-text{font-size:12px;font-weight:600;color:#64748b!important}
.memo-sub{font-size:10.5px;color:#94a3b8!important;margin-top:5px}

/* 🏆 완독 트로피 선반 */
.trophy-shelf{background:linear-gradient(180deg,#0b1526,#111d33);border:1px solid #24344d;
  border-radius:14px;padding:12px 14px 0;margin:6px 0 4px;box-shadow:0 6px 18px rgba(15,23,42,.14)}
.trophy-shelf.empty{background:#f8fafc;border-color:#e2e8f0;padding:6px 12px}
.trophy-shelf-top{display:flex;gap:10px;align-items:baseline;flex-wrap:wrap;margin-bottom:8px}
.trophy-count{font-size:12px;font-weight:900;color:#fbbf24!important}
.trophy-note{font-size:10.5px;color:#94a3b8!important}
.trophy-row{display:flex;flex-wrap:wrap;gap:8px;padding-bottom:10px}
.trophy-card{flex:0 1 158px;min-width:132px;background:rgba(251,191,36,.08);
  border:1px solid rgba(251,191,36,.45);border-radius:11px;padding:8px 10px 9px;
  text-align:center;border-top:3px solid var(--accent,#f59e0b)}
.trophy-cup{font-size:22px;line-height:1.1}
.trophy-name{font-size:12.5px;font-weight:900;color:#f8fafc!important;white-space:nowrap;
  overflow:hidden;text-overflow:ellipsis}
.trophy-sub{font-size:10px;color:#cbd5e1!important;margin-top:2px}
.trophy-date{font-size:10px;font-weight:800;color:#fbbf24!important;margin-top:4px}
.trophy-board{height:6px;margin:0 -14px;background:linear-gradient(180deg,#b45309,#7c2d12);
  border-radius:0 0 13px 13px}

/* 정규 시간표 표 */
.tt-wrap{background:#fff;border:1px solid #dde5f1;border-radius:13px;padding:12px;overflow-x:auto}
.tt-table{width:100%;border-collapse:separate;border-spacing:3px;min-width:820px}
.tt-table th{font-size:12px;color:#334155!important;font-weight:800;padding:5px 4px;text-align:center}
.tt-table th small{display:block;font-size:10px;color:#94a3b8;font-weight:700}
.tt-table th.is-today{color:#b45309!important}
.tt-table th.is-today small{color:#b45309}
.tt-rowhead{width:76px;background:#eef2f8;border-radius:8px;font-size:11px!important}
.tt-rowhead small{font-weight:600}
.tt-cell{border-radius:9px;padding:5px 6px;vertical-align:top;font-size:11px;line-height:1.35;
  border:1px solid rgba(15,23,42,.08)}
.act-self{background:#e8f0fe}
.act-duty{background:#fde8e8}
.act-class{background:#dbeafe}
.act-sci{background:#fef3c7}
.act-mock{background:#ede9fe}
.act-home{background:#e2e8f0}
.tt-act{font-weight:900;color:#0f172a!important;font-size:11.5px}
.tt-hours{color:#334155!important;margin-top:2px}
.tt-hours small{color:#64748b!important;font-size:9.5px}
.tt-sep{color:#94a3b8;font-weight:700;margin:0 2px}
.tt-empty{color:#94a3b8!important;font-size:10px}
.tt-meal{background:#fffbeb;border-radius:9px;text-align:center;color:#92400e!important;
  font-weight:900;font-size:11px}
.tt-meal small{display:block;color:#b45309!important;font-size:9px;font-weight:600}
.tt-none{background:#f8fafc;border-radius:9px;text-align:center;color:#cbd5e1!important}
.tt-closed{background:#f1f5f9;border-radius:9px;text-align:center;color:#64748b!important}
.tt-closed b{display:block;font-size:12px;color:#475569!important}
.tt-closed small{display:block;font-size:9.5px;color:#94a3b8!important;line-height:1.3}
.tt-legend2{display:flex;gap:12px;flex-wrap:wrap;align-items:center;margin-top:8px;
  font-size:11px;color:#475569!important}
.lg2{display:inline-flex;align-items:center;gap:4px}
.lg2 i{width:10px;height:10px;border-radius:3px;display:inline-block}
.i-duty{background:#fde8e8}.i-opt{background:#e0f2fe}.i-closed{background:#e2e8f0}
.tt-note{color:#94a3b8!important;font-size:10.5px}

/* 교과시간 표 */
.hg-wrap{background:#fff;border:1px solid #dde5f1;border-radius:13px;padding:10px;overflow-x:auto}
.hg-table{width:100%;border-collapse:collapse;min-width:700px;font-size:12px;table-layout:fixed}
.hg-table>thead>tr>th:first-child,.hg-table>tbody>tr>th:first-child{width:92px}
.hg-table th,.hg-table td{border:1px solid #e6edf7;padding:4px 5px;text-align:center;
  color:#1f2937!important}
.hg-table thead th{background:#eef2f8;color:#334155!important;font-size:11px}
.hg-table thead th small{display:block;color:#94a3b8;font-weight:600;font-size:9px}
.hg-time{background:#f8fafc;font-size:10px;color:#475569!important;width:82px}
.hg-time small{display:block;color:#94a3b8;font-size:9px;font-weight:600}
.hg-sub{font-weight:900;font-size:11.5px}
.hg-table td small{display:block;color:#64748b!important;font-size:9.5px}
.hg-empty{color:#cbd5e1!important}
.hg-closed{background:#f1f5f9;color:#94a3b8!important;font-size:10px}

/* 주간 30분 플랜 */
.sl-wrap{display:flex;gap:6px;overflow-x:auto;padding-bottom:6px}
.sl-col{flex:1 1 0;min-width:118px;background:#fff;border:1px solid #dde5f1;border-radius:11px;
  padding:7px 7px 9px}
.sl-col.is-today{border-color:#f59e0b;box-shadow:0 0 0 2px rgba(245,158,11,.22)}
.sl-head{font-size:12px;font-weight:900;color:#334155!important;text-align:center}
.sl-head small{display:block;font-size:10px;color:#94a3b8;font-weight:600}
.sl-total{font-size:10px;color:#1d4ed8!important;font-weight:800;text-align:center;margin:2px 0 5px}
.sl-list{list-style:none;margin:0;padding:0}
.sl-list li{border-top:1px dashed #e2e8f0;padding:4px 0;font-size:10.5px;line-height:1.35}
.sl-list li b{display:block;color:#475569!important;font-size:10px}
.sl-sub{font-weight:900;margin-right:3px}
.sl-book{color:#334155!important;font-size:10px}
.sl-goal{display:block;color:#94a3b8!important;font-size:9.5px}
.sl-empty,.sl-closed{font-size:10px;color:#94a3b8!important;text-align:center;padding:10px 0}
.sl-closed b,.sl-closed{color:#b45309!important;font-weight:800}
.sl-closed small{display:block;color:#94a3b8!important;font-size:9px}

/* 하루 30분 블록 */
.day-slots{background:#fff;border:1px solid #dde5f1;border-radius:12px;padding:8px 10px}
.slot-row{display:flex;gap:8px;align-items:center;padding:4px 0;border-bottom:1px dashed #eef2f8}
.slot-time{width:52px;font-size:11px;font-weight:800;color:#475569!important;text-align:center;
  line-height:1.2}
.slot-time small{font-size:9px;color:#94a3b8;font-weight:600}
.slot-bar{flex:1;border-left:5px solid #4f83ff;background:#f8fbff;border-radius:7px;
  padding:5px 9px;font-size:12px}
.slot-bar span{color:#334155!important;margin-left:6px;font-size:11px}
.slot-bar em{color:#94a3b8!important;font-style:normal;margin-left:6px;font-size:10.5px}
.slot-min{width:38px;text-align:right;font-size:10px;color:#94a3b8!important}
.slot-sum{font-size:11px;color:#475569!important;margin-top:6px;text-align:right}

/* 월간 플래너 */
.mg{background:#fff;border:1px solid #dde5f1;border-radius:13px;padding:10px}
.mg-heads,.mg-week{display:grid;grid-template-columns:repeat(7,1fr);gap:5px}
.mg-head{text-align:center;font-size:11px;font-weight:800;color:#475569!important;padding-bottom:4px}
.mg-week{margin-bottom:5px}
.mg-cell{border:1px solid #e2e9f4;border-radius:9px;padding:5px 6px;min-height:66px;background:#fbfdff}
.mg-blank{background:transparent;border:none}
.mg-weekend{background:#f6f8ff}
.mg-closed{background:#f1f5f9}
.mg-selected{border-color:#f59e0b;box-shadow:0 0 0 2px rgba(245,158,11,.26)}
.mg-today{background:#fffbeb}
.mg-date{font-size:12px;font-weight:900;color:#0f172a!important;display:flex;
  justify-content:space-between;align-items:baseline}
.mg-date small{font-size:9.5px;color:#94a3b8;font-weight:700}
.mg-holiday{font-size:9.5px;color:#b91c1c!important;font-weight:800;margin-top:3px;line-height:1.25}
.mg-plan{font-size:10px;color:#1d4ed8!important;font-weight:800;margin-top:3px}

/* 안내 표 */
.guide-table{width:100%;border-collapse:collapse;font-size:12px}
.guide-table th{background:#eef2f8;color:#334155!important;font-weight:800;padding:6px 5px;border:1px solid #e2e9f4;text-align:left}
.guide-table td{padding:6px 5px;border:1px solid #e2e9f4;color:#1f2937!important;font-size:12px}

/* 차감 이력 */
.dd-logs ul{list-style:none;padding:0;margin:0;font-size:12px}
.dd-logs li{padding:3px 0;color:#334155!important;border-bottom:1px dashed #eef2f8}
.dd-logs li small{color:#94a3b8;margin-left:6px}
.dd-logs .minus{color:#b91c1c;font-weight:900}

/* 그래프 */
.chart{position:relative;background:#0b1526;border-radius:12px;padding:16px 12px 6px;
  margin:6px 0 4px;overflow:hidden}
.chart-cols{position:relative;display:flex;gap:8px;align-items:flex-end;height:100%}
.col{flex:1;display:flex;flex-direction:column;justify-content:flex-end;height:100%;min-width:0}
.bar-area{position:relative;flex:1;display:flex;flex-direction:column;justify-content:flex-end;
  align-items:center;min-height:0}
.bar{width:72%;max-width:58px;border-radius:6px 6px 3px 3px;transition:height .7s ease}
.bar-val{font-size:11px;font-weight:800;color:#f8fafc!important;margin-bottom:3px}
.bar-lbl{font-size:11px;color:#cbd5e1!important;text-align:center;padding-top:5px;white-space:nowrap;
  overflow:hidden;text-overflow:ellipsis}

/* 입력·버튼: 어느 테마에서도 글자가 보이게 */
div[data-testid="stTextInput"] input,div[data-testid="stNumberInput"] input,
div[data-testid="stDateInput"] input,[data-baseweb="input"] input,[data-baseweb="textarea"] textarea{
  background:#101a2c!important;color:#f8fafc!important;-webkit-text-fill-color:#f8fafc!important;
  caret-color:#fbbf24!important;font-weight:600!important}
div[data-testid="stTextInput"] [data-baseweb="input"],div[data-testid="stNumberInput"] [data-baseweb="input"]{
  background:#101a2c!important;border:1px solid #52627a!important;border-radius:8px!important}
div[data-testid="stSelectbox"] [data-baseweb="select"]>div,div[data-testid="stMultiSelect"] [data-baseweb="select"]>div{
  background:#101a2c!important;border-color:#52627a!important}
div[data-testid="stSelectbox"] [data-baseweb="select"] *,div[data-testid="stMultiSelect"] [data-baseweb="select"] *{
  color:#f8fafc!important;-webkit-text-fill-color:#f8fafc!important}
.stButton>button,.stFormSubmitButton>button{background:#172033!important;color:#fff!important;
  border:1px solid #334155!important;font-weight:700!important}
.stButton>button p,.stButton>button span,.stFormSubmitButton>button p{color:#fff!important}
.stButton>button:hover,.stFormSubmitButton>button:hover{border-color:#fbbf24!important}
.stButton>button[kind="primary"],.stFormSubmitButton>button[kind="primary"],
.stFormSubmitButton>button[kind="primaryFormSubmit"]{
  background:#fbbf24!important;border-color:#d99b08!important}
.stButton>button[kind="primary"] p,.stButton>button[kind="primary"] span,
.stFormSubmitButton>button[kind="primary"] p,
.stFormSubmitButton>button[kind="primaryFormSubmit"] p{color:#172033!important;font-weight:900!important}
div[data-testid="stDownloadButton"] button{background:#fbbf24!important;border:1px solid #d99b08!important}
div[data-testid="stDownloadButton"] button *{color:#172033!important;font-weight:900!important}
[data-testid="stExpander"] details summary{background:#eef2f8!important;border-radius:8px!important}
[data-testid="stExpander"] details summary *{color:#16213a!important;font-weight:700!important}
[data-baseweb="tab-list"] button[aria-selected="true"]{color:#b45309!important;font-weight:900!important}
/* 학생 탭 4개가 폰 폭에서도 한 눈에 들어오게 (Streamlit 1.5x+ 는 div[role=tab]) */
[data-testid="stTabs"] [role="tablist"]{gap:2px!important;overflow-x:auto!important}
[data-testid="stTabs"] [role="tab"],[data-testid="stTabs"] [role="tab"] *{
  padding:0!important;white-space:nowrap!important;font-size:13px!important}
[data-testid="stTabs"] [role="tab"]{padding:8px 9px!important}
[data-testid="stTabs"] [role="tab"][aria-selected="true"],
[data-testid="stTabs"] [role="tab"][aria-selected="true"] *{color:#b45309!important;font-weight:900!important}
@media (max-width:640px){
  [data-testid="stTabs"] [role="tab"]{padding:7px 5px!important}
  [data-testid="stTabs"] [role="tab"],[data-testid="stTabs"] [role="tab"] *{
    font-size:11.5px!important;letter-spacing:-.3px}
}

/* 브랜드 로고 */
.brand-bar{display:flex;justify-content:space-between;align-items:center;gap:10px;padding:0 2px 8px}
.brand-left{display:flex;align-items:center;gap:10px}
.brand-left img.logo-hwang{height:34px;display:block;background:#fff;border-radius:8px;padding:3px 6px}
.brand-app{font-size:12px;font-weight:900;letter-spacing:2.4px;color:#0f172a!important}
.brand-right{display:flex;align-items:center;gap:8px}
.brand-right img.logo-daesung{height:28px;display:block}
.hero-logo img{height:44px;display:block}
.hero-logo{background:#fff;border-radius:10px;padding:5px 8px;display:flex;align-items:center;
  box-shadow:0 2px 8px rgba(0,0,0,.25)}
.hero-main{flex:1 1 auto;min-width:0;margin-left:6px}
.hero-logo2 img{height:22px;display:block;background:#fff;border-radius:6px;padding:2px 5px}
.hero-logo2{margin-top:10px;display:flex;justify-content:flex-end}

/* 자기주도 학습 플랜(엑셀형) */
.wk{background:#fff;border:1px solid #cbd5e1;border-radius:10px;padding:10px 12px 8px;
  box-shadow:0 3px 14px rgba(15,23,42,.06)}
.wk-top{display:flex;justify-content:space-between;align-items:flex-end;gap:10px;
  border-bottom:2px solid #0f172a;padding-bottom:6px;margin-bottom:8px;flex-wrap:wrap}
.wk-title{display:flex;align-items:center;gap:10px}
.wk-logo img{height:38px;display:block}
.wk-h1{font-size:20px;font-weight:900;letter-spacing:1px;color:#0f172a!important}
.wk-meta{display:flex;align-items:center;gap:8px;font-size:11px;color:#475569!important;flex-wrap:wrap}
.wk-meta b{font-size:12px;color:#0f172a!important}
.wk-badge{background:#eef2f8;color:#475569;font-weight:900;border-radius:999px;padding:2px 8px;font-size:10px}
.wk-badge.on{background:#dcfce7;color:#166534}
.wk-scroll{overflow-x:auto}
table.wk-table{border-collapse:collapse;width:100%;min-width:780px;table-layout:fixed}
.wk-table th,.wk-table td{border:1px solid #94a3b8;padding:2px 4px;text-align:center;
  vertical-align:middle;font-size:11px;color:#1f2937!important;height:29px}
.wk-table thead th{background:#f1f5f9;font-weight:900;font-size:11.5px;color:#0f172a!important}
.wk-time{background:#f8fafc;font-size:9.5px;font-weight:800;color:#334155!important;white-space:nowrap}
col.wk-c-time{width:80px}
.wk-day.is-today{background:#fef3c7!important;color:#92400e!important}
.wk-guide-head{background:#fff7ed!important;font-size:9.5px!important;color:#9a3412!important}
.wk-guide{background:#fffdf7;font-size:9px;color:#78350f!important;text-align:left!important;padding:1px 4px!important}
.wk-guide small{display:block;color:#92400e;font-size:8.5px;font-weight:700}
.g-yellow{background:#fde047!important;color:#713f12!important;font-weight:900}
.g-blue{background:#bfdbfe!important;color:#1e3a8a!important;font-weight:900}
.g-red{background:#f87171!important;color:#7f1d1d!important;font-weight:900}
.wkc-voca{background:#ecfdf5;color:#047857!important;font-weight:900;font-size:10px!important}
.wkc-meal{background:#fffbeb;color:#92400e!important;font-weight:900;font-size:10px!important}
.wkc-injae{background:#fde047!important;color:#713f12!important;font-weight:900;font-size:10px!important}
.wkc-study{background:#f8fbff}
.wkc-in{display:flex;flex-direction:column;line-height:1.2}
.wkc-in b{font-size:10px}
.wkc-in span{font-size:9px;color:#334155!important}
.wkc-in em{font-size:8.5px;color:#64748b!important;font-style:normal}
.wk-legend{display:flex;gap:10px;flex-wrap:wrap;font-size:10px;color:#475569!important;margin-top:6px}
.i-fixed{background:#fde047}
.wk-bottom{display:flex;justify-content:center;align-items:center;gap:8px;margin-top:8px;
  border-top:1px dashed #cbd5e1;padding-top:6px}
.wk-bottom img{height:26px}
.wk-bottom span{font-size:9.5px;color:#64748b!important;font-weight:800;letter-spacing:.5px}

/* 주간 합계 지표 */
.ws{margin:8px 0 2px}
.ws-row{display:flex;gap:8px;flex-wrap:wrap}
.ws-box{flex:1 1 110px;background:#fff;border:1px solid #dde5f1;border-radius:10px;padding:6px 10px;
  display:flex;flex-direction:column;gap:1px}
.ws-box span{font-size:10px;color:#64748b!important;font-weight:700}
.ws-box b{font-size:17px;color:#0f172a!important;font-weight:900;line-height:1.2}
.ws-subs{display:flex;gap:6px;flex-wrap:wrap;margin-top:6px}
.ws-sub{flex:0 1 auto;background:#f8fbff;border:1px solid #dde5f1;border-left-width:4px;
  border-radius:8px;padding:3px 9px;display:flex;gap:6px;align-items:baseline}
.ws-sub span{font-size:10px;color:#475569!important;font-weight:800}
.ws-sub b{font-size:12px;color:#0f172a!important;font-weight:900}

/* 오늘 계획 */
.tp{background:#fff;border:1px solid #dde5f1;border-radius:12px;padding:8px 10px}
.tp-row{display:flex;gap:8px;align-items:center;padding:3px 0;border-bottom:1px dashed #eef2f8}
.tp-row:last-child{border-bottom:none}
.tp-time{width:96px;font-size:10px;font-weight:800;color:#475569!important;text-align:center}
.tp-main{flex:1;border-left:5px solid #4f83ff;background:#f8fbff;border-radius:7px;
  padding:4px 8px;font-size:11.5px}
.tp-main b{margin-right:6px}
.tp-main span{color:#334155!important}
.tp-main em{color:#94a3b8!important;font-style:normal;margin-left:6px;font-size:10px}
.tp-sum{font-size:11px;color:#475569!important;margin-top:5px;text-align:right}
.tp-note{font-size:10.5px;color:#b45309!important;margin-top:3px}
.wk-custom{background:#334155!important;border-color:#334155!important}
.wk-custom p,.wk-custom span,.wk-custom label{color:#f8fafc!important}

/* 참고 카드(자기주도 학습표·추천 교재·팁·하루 권장 시간) */
.ref-card{background:#fff;border:1px solid #dde5f1;border-radius:12px;padding:10px 12px}
.ref-h{font-size:12px;font-weight:900;color:#b45309!important;margin-bottom:5px}
.ref-table{width:100%;border-collapse:collapse;font-size:11px}
.ref-table th{text-align:left;padding:4px 6px;background:#f1f5f9;color:#334155!important;
  font-weight:800;border:1px solid #e2e8f0;width:44%;font-size:10px}
.ref-table td{padding:4px 6px;border:1px solid #e2e8f0;color:#1f2937!important;font-size:10px}
.ref-note{font-size:10px;color:#94a3b8!important;margin-top:6px;line-height:1.45}
.book-group{margin-bottom:9px}
.book-group:last-child{margin-bottom:0}
.book-head{border-left:4px solid #334155;padding-left:7px;margin-bottom:4px}
.book-head b{font-size:12px}
.book-head small{display:block;font-size:9.5px;color:#94a3b8!important}
.book-chips{display:flex;flex-wrap:wrap;gap:4px}
.book-chip{font-size:9.5px;background:#eef4ff;border:1px solid #cddcf7;color:#1e3a8a!important;
  border-radius:999px;padding:2px 7px}
.tip-list{list-style:none;margin:0;padding:0;font-size:11.5px}
.tip-list li{padding:3px 0;color:#1f2937!important;display:flex;gap:6px;align-items:center;
  border-bottom:1px dashed #eef2f8;line-height:1.35}
.tip-list li:last-child{border-bottom:none}
.tip-no{background:#fbbf24;color:#172033!important;font-weight:900;border-radius:50%;
  width:16px;height:16px;display:inline-flex;align-items:center;justify-content:center;
  font-size:9.5px;flex:0 0 16px}
.guide-chip{display:inline-block;border-radius:3px;padding:2px 6px;font-size:9.5px;font-weight:800}

/* 학습 시작·마감 팝업 */
.popup-card{background:#fffbeb;border:2px solid #f59e0b;border-radius:14px;padding:12px 14px;
  margin:8px 0 6px;box-shadow:0 10px 26px rgba(180,83,9,.18);animation:pop .35s ease}
@keyframes pop{from{transform:scale(.97);opacity:.4}to{transform:scale(1);opacity:1}}
.popup-h{font-size:15px;font-weight:900;color:#b45309!important;margin-bottom:6px}
.dlg-time{font-size:13px;color:#334155!important;margin:2px 0 6px}
.dlg-time b{color:#0f172a!important;font-size:15px}
.dlg-note{font-size:10.5px;color:#94a3b8!important;margin-top:6px}

/* 휴대폰 */
@media (max-width: 640px){
  .block-container{padding-top:1rem}
  .hero{flex-direction:column;align-items:flex-start;justify-content:flex-start;gap:8px;padding:16px 18px}
  .hero h2{font-size:20px}
  .hero-right{text-align:left;font-size:11px}
  .hero-right b{font-size:18px}
  .bottle-card{flex:1 1 44%;max-width:none;padding:8px 6px}
  .habit-row{flex-direction:column;gap:8px}
  .streak-card{flex:1 1 auto;padding:10px 12px}
  .streak-days{font-size:15px}
  .trophy-card{flex:1 1 44%}
  .trophy-note{display:none}
  .bottle-pct{font-size:20px}
  .sl-col{min-width:132px}
  .mg-cell{min-height:56px;padding:4px}
  .mg-holiday,.mg-plan{font-size:8.5px}
  .dd-logs li{font-size:11px}
  .brand-app{display:none}
  .brand-left img.logo-hwang{height:28px}
  .brand-right img.logo-daesung{height:22px}
  .login-hero{padding:22px 14px}
  .login-hero h2{font-size:21px;line-height:1.32;letter-spacing:-.6px}
  .lh-sub{font-size:12.5px;line-height:1.6}
  .hero-logo img{height:34px}
  .hero-logo2 img{height:20px;margin-top:4px}
  .wk-h1{font-size:15px;letter-spacing:0}
  .wk-logo img{height:28px}
  .wk-top{align-items:flex-start}
  .wk-meta{font-size:10px}
  .tp-time{width:78px;font-size:9px}
}
[data-testid="stSidebar"]{background:#0f172a!important}
[data-testid="stSidebar"] *{color:#f8fafc!important;-webkit-text-fill-color:#f8fafc!important}
[data-testid="stSidebar"] [data-testid="stCaptionContainer"] *{color:#cbd5e1!important}
"""


def inject(st) -> None:
    st.markdown(f"<style>{CSS}</style>", unsafe_allow_html=True)
