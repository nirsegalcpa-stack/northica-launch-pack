'use strict';
/* Northica Tax Tycoon v2 — self-contained, no network, no storage beyond a local best score. */

/* ────────────────────────────── data ────────────────────────────── */

const CA_CHAPTERS = ['Ontario','British Columbia','Alberta','Quebec','Manitoba','Saskatchewan',
  'Nova Scotia','New Brunswick','Prince Edward Island','Newfoundland and Labrador',
  'Yukon','Northwest Territories','Nunavut'];

const US_CHAPTERS = ['Alabama','Alaska','Arizona','Arkansas','California','Colorado','Connecticut',
  'Delaware','District of Columbia','Florida','Georgia','Hawaii','Idaho','Illinois','Indiana','Iowa',
  'Kansas','Kentucky','Louisiana','Maine','Maryland','Massachusetts','Michigan','Minnesota',
  'Mississippi','Missouri','Montana','Nebraska','Nevada','New Hampshire','New Jersey','New Mexico',
  'New York','North Carolina','North Dakota','Ohio','Oklahoma','Oregon','Pennsylvania','Rhode Island',
  'South Carolina','South Dakota','Tennessee','Texas','Utah','Vermont','Virginia','Washington',
  'West Virginia','Wisconsin','Wyoming'];

/* complexity 1..3 — above your tier it is out of your depth and errors are likely */
const CLIENTS_CA = [
  {title:'A student, first T1',      desc:'One T4 and a tuition slip. Straightforward, but it is their first return.',        complexity:1, fee:4,  repGain:3, risk:0.05},
  {title:'T4 and nothing else',       desc:'Single employer, no deductions. A quick return that builds trust.',                complexity:1, fee:5,  repGain:3, risk:0.05},
  {title:'A newcomer filing first',   desc:'Arrived in July. Needs residency dates handled carefully.',                        complexity:1, fee:5,  repGain:4, risk:0.10},
  {title:'Pensioner, simple',         desc:'CPP, OAS and a small pension. A clean return with a caring client.',                complexity:1, fee:4,  repGain:3, risk:0.05},
  {title:'Rental income (T776)',      desc:'One condo, shared costs, capital cost allowance questions.',                        complexity:2, fee:8,  repGain:5, risk:0.20},
  {title:'Freelancer (T2125)',        desc:'Self-employment income, home office, vehicle. Receipts are a shoebox.',             complexity:2, fee:9,  repGain:5, risk:0.25},
  {title:'Couple with FHSA and RRSP', desc:'Two returns, contribution room and a first-home plan.',                             complexity:2, fee:8,  repGain:5, risk:0.15},
  {title:'Investor with capital gains',desc:'Schedule 3, superficial losses and a T5008 full of noise.',                        complexity:2, fee:9,  repGain:6, risk:0.25},
  {title:'Small corporation (T2)',    desc:'Year-end, CCA schedule and shareholder loan. Real work, real exposure.',            complexity:3, fee:13, repGain:8, risk:0.35},
  {title:'Cross-border filer',         desc:'Canadian resident, US wages, two filing obligations and a treaty question.',         complexity:3, fee:12, repGain:8, risk:0.40}
];

const CLIENTS_US = [
  {title:'A student, first 1040',     desc:'One W-2, standard deduction. Their first return.',                                  complexity:1, fee:4,  repGain:3, risk:0.05},
  {title:'W-2 and a savings account', desc:'Simple wages plus a little interest. Clean and quick.',                             complexity:1, fee:5,  repGain:3, risk:0.05},
  {title:'Newcomer, first filing',     desc:'Arrived mid-year. Residency and treaty questions on a simple return.',              complexity:1, fee:5,  repGain:4, risk:0.10},
  {title:'Retiree with Social Security',desc:'SSA-1099 and a small pension. Straightforward with care.',                         complexity:1, fee:4,  repGain:3, risk:0.05},
  {title:'Freelancer (Schedule C)',   desc:'Self-employment income, expenses, and self-employment tax.',                        complexity:2, fee:9,  repGain:5, risk:0.25},
  {title:'Rental property (Schedule E)',desc:'One duplex, depreciation and shared expenses.',                                  complexity:2, fee:8,  repGain:5, risk:0.20},
  {title:'Family with child tax credit',desc:'Dependents, credits and a filing status that matters.',                           complexity:2, fee:8,  repGain:5, risk:0.15},
  {title:'Investor (Schedule D)',     desc:'Brokerage 1099-B, sales and a wash-sale catch.',                                    complexity:2, fee:9,  repGain:6, risk:0.25},
  {title:'S corporation (1120-S)',    desc:'K-1s, reasonable compensation and basis tracking.',                                 complexity:3, fee:13, repGain:8, risk:0.35},
  {title:'Cross-border filer',         desc:'US citizen abroad, foreign accounts and a treaty question.',                        complexity:3, fee:12, repGain:8, risk:0.40}
];

/* compliance moments — the whole point of the game */
const EVENTS = [
  {
    title:'A photo of their SIN by email',
    desc:'A new client emails a phone photo of their SIN, their driver’s licence and a bank statement.',
    options:[
      {text:'Save the photo and get on with the return', message:'Never accept identity documents by email. Delete the message, tell them why, and send the secure upload link.', good:false, rep:-10},
      {text:'Ask them to delete it and upload through the secure portal', message:'Correct. Documents go through a secure link; SIN and SSN never travel by email or chat.', good:true, rep:+8},
      {text:'Forward it to your own inbox so it is easier to find', message:'Forwarding spreads the exposure. Delete, educate, use the secure upload instead.', good:false, rep:-10}
    ]
  },
  {
    title:'“Guarantee me a big refund”',
    desc:'A new client wants you to promise a $9,000 refund before you have seen a single slip.',
    options:[
      {text:'Promise it to win the job', message:'A refund cannot be known before the return is prepared, and promising one is a misrepresentation.', good:false, rep:-12},
      {text:'Explain that the refund depends on the slips, and prepare the return first', message:'Correct. You can only tell them the number after the work is done.', good:true, rep:+8},
      {text:'Say “probably, most people get thousands back”', message:'A vague promise is still a promise. Keep it factual.', good:false, rep:-8}
    ]
  },
  {
    title:'Cash for referrals',
    desc:'A friend offers to send you clients for $200 each, paid in cash, no paperwork.',
    options:[
      {text:'Pay it — it is just a thank-you', message:'Paid referrals for regulated services need to follow the rules of each licence, in writing, and a cash envelope does not.', good:false, rep:-10},
      {text:'Decline, and explain that referral arrangements have to follow the rules for each regulated service', message:'Correct. Referral compensation is regulated — agreeing in cash is how practices get into trouble.', good:true, rep:+8},
      {text:'Pay it out of the client’s fee without telling them', message:'Undisclosed compensation is worse than the original problem.', good:false, rep:-12}
    ]
  },
  {
    title:'Six paid returns, no EFILE number',
    desc:'It is March. You have prepared six paid returns on paper and you do not have an EFILE number.',
    options:[
      {text:'Keep filing on paper — it has worked so far', message:'In Canada, if you prepare more than five returns a year for a fee you must file electronically. Apply for an EFILE number.', good:false, rep:-10},
      {text:'Apply for an EFILE number now and file electronically', message:'Correct. The CRA requires electronic filing above five paid returns, and the application includes suitability screening.', good:true, rep:+8},
      {text:'Ask a colleague to e-file them under their number', message:'Filing under someone else’s number misuses their credentials.', good:false, rep:-12}
    ]
  },
  {
    title:'“Put the refund in your account”',
    desc:'A client asks you to receive their refund in your own bank account and pass it on later.',
    options:[
      {text:'Accept — it saves them a step', message:'Never. A refund goes to the taxpayer’s own account with the tax authority.', good:false, rep:-12},
      {text:'Refuse, and set up the refund to the client’s own account', message:'Correct. Money never passes through your account.', good:true, rep:+8},
      {text:'Accept but keep only a small handling fee', message:'Taking a cut of someone’s refund is exactly the pattern regulators look for.', good:false, rep:-12}
    ]
  }
];

const FACTS = [
  ['Filing dates, Canada','A T1 is due 30 April. Self-employed filers have until 15 June to file, but any balance owing is still due 30 April.'],
  ['Filing dates, United States','Form 1040 is due 15 April. An extension to file is not an extension to pay.'],
  ['GST/HST registration','Register once revenue from taxable supplies exceeds $30,000 over a single quarter or the last four consecutive quarters.'],
  ['EFILE in Canada','If you prepare more than five returns a year for a fee, the CRA requires electronic filing. You need an EFILE number and must pass suitability screening.'],
  ['PTIN in the United States','Anyone paid to prepare or help prepare federal returns needs a PTIN from the IRS, renewed every year.'],
  ['Records and privacy','Keep books and receipts for at least six years in Canada. Documents move through a secure portal — SIN and SSN never go by email.']
];

/* ────────────────────────────── state ────────────────────────────── */

const S = {
  name:'TaxBoss', country:'CA', chapter:'Ontario',
  deck:[], i:0, credits:0, rep:0, busy:false,
  log:[], factsSeen:new Set(), resolved:0
};

const $ = (id) => document.getElementById(id);

/* ────────────────────────────── helpers ────────────────────────────── */

function shuffle(a){
  for(let i=a.length-1;i>0;i--){ const j = Math.floor(Math.random()*(i+1)); [a[i],a[j]]=[a[j],a[i]]; }
  return a;
}

function tierOf(rep){
  if (rep >= 85) return {name:'Practice Owner', n:3};
  if (rep >= 55) return {name:'Senior Preparer', n:2};
  if (rep >= 25) return {name:'Preparer', n:2};
  return {name:'Trainee', n:1};
}

function money(n){ return (n>0?'+':'') + n; }

/* ────────────────────────────── setup ────────────────────────────── */

function fillChapters(){
  const list = S.country === 'CA' ? CA_CHAPTERS : US_CHAPTERS;
  const sel = $('inChapter');
  sel.innerHTML = '';
  list.forEach(name => {
    const o = document.createElement('option');
    o.value = name; o.textContent = name;
    sel.appendChild(o);
  });
  S.chapter = list[0];
}

document.querySelectorAll('.segbtn').forEach(btn => {
  btn.addEventListener('click', () => {
    document.querySelectorAll('.segbtn').forEach(b => b.classList.remove('is-on'));
    btn.classList.add('is-on');
    S.country = btn.dataset.country;
    fillChapters();
  });
});

function startSeason(){
  S.name = ($('inName').value || '').trim() || 'TaxBoss';
  S.chapter = $('inChapter').value;
  S.deck = buildDeck();
  S.i = 0; S.credits = 0; S.rep = 0; S.busy = false; S.log = []; S.resolved = 0;

  $('scrStart').classList.add('hidden');
  $('scrEnd').classList.add('hidden');
  $('scrPlay').classList.remove('hidden');
  render();
}

function buildDeck(){
  const pool = S.country === 'CA' ? CLIENTS_CA : CLIENTS_US;
  const clients = shuffle(pool.slice()).slice(0,10).map(c => ({kind:'client', data:c}));
  const events  = shuffle(EVENTS.slice()).slice(0,2).map(e => ({kind:'event', data:e}));
  const deck = clients.slice();
  deck.splice(3, 0, events[0]);
  deck.splice(8, 0, events[1]);
  return deck;
}

/* ────────────────────────────── render ────────────────────────────── */

function render(){
  const item = S.deck[S.i];
  if (!item) { endSeason(); return; }

  const tier = tierOf(S.rep);
  $('hudWeek').textContent = S.i + 1;
  $('hudDeadline').textContent = S.country === 'CA' ? 'Apr 30' : 'Apr 15';
  $('hudCredits').textContent = S.credits;
  $('hudRep').textContent = S.rep;
  $('hudTier').textContent = tier.name;

  $('cardNote').classList.add('hidden');
  $('cardActions').innerHTML = '';

  if (item.kind === 'client') renderClient(item.data, tier);
  else renderEvent(item.data);

  renderLog();
}

function renderClient(c, tier){
  $('cardKind').textContent = 'Client · week ' + (S.i + 1);
  $('cardTitle').textContent = c.title;
  $('cardDesc').textContent = c.desc;

  const chips = $('cardChips');
  chips.innerHTML = '';
  const add = (text, cls) => {
    const s = document.createElement('span');
    s.className = 'chip' + (cls ? ' ' + cls : '');
    s.textContent = text;
    chips.appendChild(s);
  };
  add('Complexity ' + '●'.repeat(c.complexity) + '○'.repeat(3 - c.complexity));
  add(money(c.fee) + ' credits', 'good');
  if (c.complexity > tier.n) add('Above your tier', 'risk');

  const actions = $('cardActions');
  actions.appendChild(choice('Prepare the return',
    c.complexity > tier.n ? 'Above your tier — errors are likely' : 'Expect ' + money(c.fee) + ' credits',
    () => fileReturn(c)));
  actions.appendChild(choice('Ask for an extension',
    'Safe: +2 reputation, no credits', () => {
      S.rep += 2;
      push('Asked ' + c.title + ' for an extension', '+2 reputation');
      next();
    }));
  actions.appendChild(choice('Pass on the client',
    'No gain, no loss — the week still goes by', () => {
      push('Passed on ' + c.title, 'week spent');
      next();
    }));
}

function renderEvent(e){
  $('cardKind').textContent = 'Compliance · week ' + (S.i + 1);
  $('cardTitle').textContent = e.title;
  $('cardDesc').textContent = e.desc;
  $('cardChips').innerHTML = '<span class="chip risk">Judgement call</span><span class="chip">Reputation at stake</span>';

  const actions = $('cardActions');
  e.options.forEach(o => {
    actions.appendChild(choice(o.text, o.good ? '' : '', () => answerEvent(e, o)));
  });
}

function choice(title, sub, onClick){
  const b = document.createElement('button');
  b.type = 'button';
  b.className = 'choice';
  const strong = document.createElement('span');
  strong.textContent = title;
  b.appendChild(strong);
  if (sub){ const sm = document.createElement('small'); sm.textContent = sub; b.appendChild(sm); }
  b.addEventListener('click', () => { if (!S.busy) { S.busy = true; onClick(); } });
  return b;
}

function fileReturn(c){
  const tier = tierOf(S.rep);
  let msg, gain = 0;

  if (c.complexity > tier.n && Math.random() < 0.6){
    S.rep = Math.max(0, S.rep - 8);
    msg = ['Mistake on ' + c.title + ' — the return was above your tier.', '−8 reputation'];
    showNote('A return above your tier went wrong. In practice you would have this reviewed before filing.', 'bad');
  } else {
    gain = c.fee;
    S.credits += gain;
    S.rep += c.repGain;
    let note = '+ ' + gain + ' credits, +' + c.repGain + ' reputation';
    if (Math.random() < c.risk){
      const hit = Math.min(4, S.credits);
      S.credits -= hit;
      note += ' · review cost ' + hit + ' credits';
      showNote('A CRA or IRS review landed on this file. Nothing wrong with the return — the time still costs you.', 'bad');
    }
    msg = ['Filed ' + c.title, note];
  }

  S.resolved++;
  push(msg[0], msg[1]);
  next();
}

function answerEvent(e, o){
  S.rep = Math.max(0, S.rep + o.rep);
  showNote(o.message, o.good ? 'good' : 'bad');
  push(e.title + ' — ' + (o.good ? 'handled correctly' : 'handled badly'),
       money(o.rep) + ' reputation');
  S.busy = false;
  const box = $('cardActions');
  box.innerHTML = '';
  const cont = document.createElement('button');
  cont.type = 'button';
  cont.className = 'primary';
  cont.textContent = 'Next week →';
  cont.addEventListener('click', next);
  box.appendChild(cont);
}

function showNote(text, kind){
  const n = $('cardNote');
  n.textContent = text;
  n.className = 'note' + (kind === 'bad' ? ' bad' : kind === 'good' ? ' good' : '');
}

function push(line, detail){
  S.log.unshift({line, detail, week:S.i + 1});
}

function renderLog(){
  const ol = $('logList');
  ol.innerHTML = '';
  S.log.slice(0, 6).forEach(entry => {
    const li = document.createElement('li');
    const b = document.createElement('b');
    b.textContent = 'W' + entry.week + ' · ';
    li.appendChild(b);
    li.appendChild(document.createTextNode(entry.line + (entry.detail ? ' — ' + entry.detail : '')));
    ol.appendChild(li);
  });
}

function next(){
  S.busy = false;
  S.i++;
  if (S.i >= S.deck.length) endSeason();
  else render();
}

/* ────────────────────────────── end ────────────────────────────── */

function endSeason(){
  const score = S.credits + S.rep * 2;
  const tier = tierOf(S.rep);
  const bestKey = 'ntt:v2:' + S.country + ':' + S.chapter;
  let best = 0;
  try { best = parseInt(localStorage.getItem(bestKey) || '0', 10) || 0; } catch (e) { best = 0; }
  const isBest = score > best;
  if (isBest) { try { localStorage.setItem(bestKey, String(score)); } catch (e) {} }

  $('scrPlay').classList.add('hidden');
  $('scrStart').classList.add('hidden');
  $('scrEnd').classList.remove('hidden');

  $('endRank').textContent = tier.name;
  $('endScore').textContent = score;
  $('endCredits').textContent = S.credits;
  $('endRep').textContent = S.rep;
  $('endBest').textContent = (isBest ? score : best) + (isBest ? ' (new)' : '');
  $('endLine').textContent = S.name + ' finished the season in ' + S.chapter + ' with ' +
    S.resolved + ' of 10 returns prepared' + (isBest ? ' — a new chapter best.' : '.');

  // send the player to the registration page for their country
  const cta = $('endCta');
  if (cta) {
    cta.href = S.country === 'CA'
      ? 'https://northica-signup.fly.dev/ca/en/on.html?utm_source=game&utm_campaign=free-course-v1'
      : 'https://northica-signup.fly.dev/us/en/tx.html?utm_source=game&utm_campaign=free-course-v1';
  }

  window.scrollTo({top:0, behavior:'smooth'});
}

/* ────────────────────────────── drawer ────────────────────────────── */

function openDrawer(){
  const dl = $('factList');
  dl.innerHTML = '';
  FACTS.forEach(([t, d]) => {
    const dt = document.createElement('dt'); dt.textContent = t;
    const dd = document.createElement('dd'); dd.textContent = d;
    dl.appendChild(dt); dl.appendChild(dd);
  });
  $('drawer').classList.remove('hidden');
  $('btnCloseDrawer').focus();
}
function closeDrawer(){ $('drawer').classList.add('hidden'); $('btnLearn').focus(); }

/* ────────────────────────────── wiring ────────────────────────────── */

$('btnStart').addEventListener('click', startSeason);
$('inName').addEventListener('keydown', e => { if (e.key === 'Enter') startSeason(); });
$('btnLearn').addEventListener('click', openDrawer);
$('btnCloseDrawer').addEventListener('click', closeDrawer);
$('drawer').addEventListener('click', e => { if (e.target.id === 'drawer') closeDrawer(); });
document.addEventListener('keydown', e => { if (e.key === 'Escape') closeDrawer(); });

$('btnAgain').addEventListener('click', () => {
  $('scrEnd').classList.add('hidden');
  $('scrStart').classList.remove('hidden');
  $('btnStart').focus();
});

$('btnCopy').addEventListener('click', async () => {
  const score = S.credits + S.rep * 2;
  const text = 'I scored ' + score + ' as a ' + tierOf(S.rep).name + ' in Northica Tax Tycoon — 5 minutes, free. ' +
               'Fictional points, no cash value.';
  try {
    await navigator.clipboard.writeText(text);
    $('btnCopy').textContent = 'Copied ✓';
    setTimeout(() => { $('btnCopy').textContent = 'Copy result'; }, 1800);
  } catch (e) {
    const ta = document.createElement('textarea');
    ta.value = text; document.body.appendChild(ta); ta.select();
    try { document.execCommand('copy'); } catch (err) {}
    document.body.removeChild(ta);
    $('btnCopy').textContent = 'Copied ✓';
  }
});

fillChapters();
