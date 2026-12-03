// The money flow chart for the landing page, plus the currency table. Same anatomy as the app's FlowChart
// (docs/design/corriente.md): where money came from, the three groups, where it ended up.
// Plain SVG, no dependencies. All figures are synthetic.
;(function () {
  'use strict'

  var NS = 'http://www.w3.org/2000/svg'
  var reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)')

  // November and October are the demo household's months, rounded to whole pounds; the 12 months
  // are made up to match. Each source splits across the groups in the same shares.
  var SOURCES = [
    { id: 'alex', name: 'Alex salary' },
    { id: 'sam', name: 'Sam salary' },
    { id: 'extra', name: 'Other income' },
  ]
  var GROUPS = [
    { id: 'housing', name: 'Bills and housing', colour: '--flow-housing', dests: ['home', 'bills', 'tax', 'insurance'] },
    { id: 'everyday', name: 'Everyday spending', colour: '--flow-everyday', dests: ['kids', 'food', 'transport', 'shopping', 'other'] },
    { id: 'saved', name: 'Saved and invested', colour: '--flow-saved', dests: ['harbour', 'brightwave', 'left'] },
  ]
  var DESTS = {
    home: 'Housing', bills: 'Bills', tax: 'Tax', insurance: 'Insurance',
    kids: 'Kids', food: 'Food', transport: 'Transport', shopping: 'Shopping', other: 'Other',
    harbour: 'Harbour Savings', brightwave: 'Brightwave Invest', left: 'Left in accounts',
  }

  var PERIODS = {
    nov: {
      title: 'Where November went',
      in: { alex: { housing: 1258, everyday: 1115, saved: 1846 }, sam: { housing: 753, everyday: 667, saved: 1105 }, extra: { housing: 71, everyday: 64, saved: 105 } },
      out: { home: 1615, bills: 233, tax: 176, insurance: 58, kids: 672, food: 551, transport: 201, shopping: 157, other: 265, harbour: 1850, brightwave: 500, left: 706 },
    },
    oct: {
      title: 'Where October went',
      in: { alex: { housing: 1238, everyday: 1072, saved: 1874 }, sam: { housing: 744, everyday: 644, saved: 1126 }, extra: { housing: 71, everyday: 61, saved: 107 } },
      out: { home: 1615, bills: 204, tax: 176, insurance: 58, kids: 672, food: 676, transport: 156, shopping: 98, other: 175, harbour: 1850, brightwave: 500, left: 757 },
    },
    year: {
      title: 'Where the last 12 months went',
      in: { alex: { housing: 14864, everyday: 13331, saved: 22455 }, sam: { housing: 8892, everyday: 7975, saved: 13433 }, extra: { housing: 845, everyday: 758, saved: 1277 } },
      out: { home: 19380, bills: 2760, tax: 1760, insurance: 701, kids: 8064, food: 7410, transport: 2280, shopping: 1620, other: 2690, harbour: 22200, brightwave: 6000, left: 8965 },
    },
  }

  var money = new Intl.NumberFormat('en-GB', { style: 'currency', currency: 'GBP', maximumFractionDigits: 0 })
  var fmt = function (v) { return money.format(Math.round(v)) }

  // Turn a period into nodes and links with values.
  function model(p) {
    var nodes = {}
    var links = []
    SOURCES.forEach(function (s) {
      var v = 0
      GROUPS.forEach(function (g) { v += p.in[s.id][g.id] || 0 })
      nodes[s.id] = { id: s.id, name: s.name, col: 0, value: v, colour: '--flow-source' }
    })
    GROUPS.forEach(function (g) {
      var v = 0
      SOURCES.forEach(function (s) {
        var w = p.in[s.id][g.id] || 0
        v += w
        links.push({ id: s.id + '>' + g.id, from: s.id, to: g.id, value: w, colour: g.colour })
      })
      nodes[g.id] = { id: g.id, name: g.name, col: 1, value: v, colour: g.colour }
      g.dests.forEach(function (d) {
        nodes[d] = { id: d, name: DESTS[d], col: 2, value: p.out[d], colour: g.colour, group: g.id }
        links.push({ id: g.id + '>' + d, from: g.id, to: d, value: p.out[d], colour: g.colour })
      })
    })
    var total = 0
    SOURCES.forEach(function (s) { total += nodes[s.id].value })
    return { nodes: nodes, links: links, total: total }
  }

  var ORDER = [
    SOURCES.map(function (s) { return s.id }),
    GROUPS.map(function (g) { return g.id }),
    GROUPS.reduce(function (a, g) { return a.concat(g.dests) }, []),
  ]

  // Positions in pixels for a model at a given width.
  function layout(m, W, compact) {
    var nodeW = 12
    var H = compact ? 300 : Math.max(360, Math.min(460, W * 0.36))
    var cols = compact ? 2 : 3
    var labelRoom = compact ? 0 : Math.min(190, W * 0.2)
    var xs = compact ? [0, W - nodeW] : [0, Math.round((W - labelRoom - nodeW) * 0.5), W - labelRoom - nodeW]
    var gapMin = 14
    var k = Infinity
    for (var c = 0; c < cols; c++) {
      k = Math.min(k, (H - gapMin * (ORDER[c].length - 1)) / m.total)
    }
    var pos = {}
    for (c = 0; c < cols; c++) {
      var ids = ORDER[c]
      var used = 0
      ids.forEach(function (id) { used += Math.max(2, m.nodes[id].value * k) })
      var gap = ids.length > 1 ? (H - used) / (ids.length - 1) : 0
      var y = 0
      ids.forEach(function (id) {
        var h = Math.max(2, m.nodes[id].value * k)
        pos[id] = { x: xs[c], y: y, h: h, value: m.nodes[id].value }
        y += h + gap
      })
    }
    // Stack links inside their nodes, in column order, so bands never cross inside a node.
    var outY = {}
    var inY = {}
    var links = {}
    m.links.forEach(function (l) {
      if (!pos[l.to]) return
      var w = l.value * k
      var sy = (outY[l.from] = outY[l.from] === undefined ? pos[l.from].y : outY[l.from])
      var ty = (inY[l.to] = inY[l.to] === undefined ? pos[l.to].y : inY[l.to])
      outY[l.from] += w
      inY[l.to] += w
      links[l.id] = { x0: pos[l.from].x + nodeW, x1: pos[l.to].x, sy: sy, ty: ty, w: w, value: l.value }
    })
    return { W: W, H: H, nodeW: nodeW, pos: pos, links: links, total: m.total }
  }

  function ribbon(l) {
    var xm = (l.x0 + l.x1) / 2
    return 'M' + l.x0 + ' ' + l.sy +
      'C' + xm + ' ' + l.sy + ' ' + xm + ' ' + l.ty + ' ' + l.x1 + ' ' + l.ty +
      'L' + l.x1 + ' ' + (l.ty + l.w) +
      'C' + xm + ' ' + (l.ty + l.w) + ' ' + xm + ' ' + (l.sy + l.w) + ' ' + l.x0 + ' ' + (l.sy + l.w) + 'Z'
  }

  function el(name, attrs, parent) {
    var n = document.createElementNS(NS, name)
    for (var a in attrs) n.setAttribute(a, attrs[a])
    if (parent) parent.appendChild(n)
    return n
  }

  // ---- DOM ----
  var svg = document.getElementById('flow-svg')
  if (!svg) return
  var canvas = document.getElementById('flow-canvas')
  var tip = document.getElementById('flow-tip')
  var titleEl = document.getElementById('flow-title')
  var contextEl = document.getElementById('flow-context')
  var groupsEl = document.getElementById('flow-groups')
  var tableEl = document.getElementById('flow-table')
  var tableToggle = document.getElementById('flow-table-toggle')

  var period = 'nov'
  var current = model(PERIODS[period])
  var shown = null // layout currently drawn
  var compact = false
  var refs = null
  var anim = 0

  function build() {
    svg.textContent = ''
    var gLinks = el('g', {}, svg)
    var gNodes = el('g', {}, svg)
    var gLabels = el('g', {}, svg)
    refs = { links: {}, nodes: {}, labels: {} }

    current.links.forEach(function (l) {
      if (compact && !SOURCES.some(function (s) { return s.id === l.from })) return
      var p = el('path', { class: 'fl-link', fill: 'var(' + l.colour + ')', 'fill-opacity': '0.28', 'data-id': l.id }, gLinks)
      p.addEventListener('pointerenter', function (e) { focusOn({ link: l.id }, e) })
      p.addEventListener('pointermove', moveTip)
      p.addEventListener('pointerleave', clear)
      refs.links[l.id] = p
    })

    ORDER.forEach(function (ids, c) {
      if (compact && c === 2) return
      ids.forEach(function (id) {
        var n = current.nodes[id]
        var g = el('g', { class: 'fl-node', tabindex: '0', role: 'button', 'data-id': id }, gNodes)
        el('rect', { width: 12, rx: 3, fill: 'var(' + n.colour + ')' }, g)
        g.addEventListener('pointerenter', function (e) { focusOn({ node: id }, e) })
        g.addEventListener('pointermove', moveTip)
        g.addEventListener('pointerleave', clear)
        g.addEventListener('focus', function () { focusOn({ node: id }) })
        g.addEventListener('blur', clear)
        refs.nodes[id] = g

        var onBand = c < 2
        var t = el('text', { class: 'fl-label' + (c < 2 ? ' fl-label--strong fl-label--onband' : '') }, gLabels)
        var name = el('tspan', {}, t)
        var amt = el('tspan', { class: 'amt' }, t)
        name.textContent = n.name
        refs.labels[id] = { t: t, name: name, amt: amt, col: c, onBand: onBand }
      })
    })
  }

  function draw(L) {
    svg.setAttribute('viewBox', '0 0 ' + L.W + ' ' + L.H)
    svg.setAttribute('width', L.W)
    svg.setAttribute('height', L.H)
    for (var id in refs.links) refs.links[id].setAttribute('d', ribbon(L.links[id]))
    for (id in refs.nodes) {
      var p = L.pos[id]
      var r = refs.nodes[id].firstChild
      r.setAttribute('x', p.x)
      r.setAttribute('y', p.y)
      r.setAttribute('height', p.h)
      refs.nodes[id].setAttribute('aria-label', current.nodes[id].name + ', ' + fmt(p.value))

      var lab = refs.labels[id]
      var share = Math.round((p.value / L.total) * 100)
      if (lab.col === 2) {
        lab.t.setAttribute('x', p.x + L.nodeW + 8)
        lab.t.setAttribute('y', p.y + p.h / 2 + 4.5)
        lab.amt.setAttribute('dx', 6)
        lab.amt.textContent = fmt(p.value)
      } else {
        var leftOf = compact && lab.col === 1
        var x = leftOf ? p.x - 8 : p.x + L.nodeW + 8
        lab.t.setAttribute('text-anchor', leftOf ? 'end' : 'start')
        lab.name.setAttribute('x', x)
        lab.amt.setAttribute('x', x)
        var oneLine = p.h < 40
        if (oneLine) {
          lab.name.setAttribute('y', p.y + p.h / 2 + 5)
          lab.amt.removeAttribute('x')
          lab.amt.setAttribute('dx', 6)
          lab.amt.removeAttribute('y')
          lab.amt.setAttribute('dy', 0)
        } else {
          lab.name.setAttribute('y', p.y + 19)
          lab.amt.setAttribute('y', p.y + 37)
          lab.amt.removeAttribute('dx')
          lab.amt.removeAttribute('dy')
        }
        lab.amt.textContent = fmt(p.value) + (lab.col === 1 ? ', ' + share + '%' : '')
      }
    }
    shown = L
  }

  function lerp(a, b, t) { return a + (b - a) * t }
  function ease(t) { return 1 - Math.pow(1 - t, 3) }

  function tween(from, to) {
    cancelAnimationFrame(anim)
    if (!from || reduceMotion.matches) return draw(to)
    var start = performance.now()
    var dur = 420
    function frame(now) {
      var t = ease(Math.min(1, (now - start) / dur))
      var L = { W: to.W, H: to.H, nodeW: to.nodeW, pos: {}, links: {}, total: lerp(from.total, to.total, t) }
      for (var id in to.pos) {
        var a = from.pos[id], b = to.pos[id]
        L.pos[id] = { x: b.x, y: lerp(a.y, b.y, t), h: lerp(a.h, b.h, t), value: lerp(a.value, b.value, t) }
      }
      for (id in to.links) {
        var la = from.links[id], lb = to.links[id]
        L.links[id] = { x0: lb.x0, x1: lb.x1, sy: lerp(la.sy, lb.sy, t), ty: lerp(la.ty, lb.ty, t), w: lerp(la.w, lb.w, t) }
      }
      draw(L)
      if (t < 1) anim = requestAnimationFrame(frame)
    }
    anim = requestAnimationFrame(frame)
  }

  // ---- highlight and tooltip ----
  function related(target) {
    var links = {}, nodes = {}
    current.links.forEach(function (l) {
      if (!refs.links[l.id]) return
      var hit = target.link ? l.id === target.link : l.from === target.node || l.to === target.node
      if (hit) { links[l.id] = true; nodes[l.from] = true; nodes[l.to] = true }
    })
    if (target.node) nodes[target.node] = true
    return { links: links, nodes: nodes }
  }

  function focusOn(target, e) {
    var r = related(target)
    for (var id in refs.links) refs.links[id].setAttribute('fill-opacity', r.links[id] ? '0.55' : '0.08')
    for (id in refs.nodes) {
      var o = r.nodes[id] ? '1' : '0.35'
      refs.nodes[id].style.opacity = o
      refs.labels[id].t.style.opacity = o
    }
    var total = current.total
    var html
    if (target.link) {
      var l = current.links.filter(function (x) { return x.id === target.link })[0]
      html = '<b>' + current.nodes[l.from].name + ' to ' + current.nodes[l.to].name + '</b>' +
        '<span class="big">' + fmt(l.value) + '</span>' +
        Math.round((l.value / total) * 100) + '% of all money in.'
    } else {
      var n = current.nodes[target.node]
      var what = n.col === 0 ? 'came in' : n.col === 1 ? 'went here' : 'ended up here'
      html = '<b>' + n.name + '</b><span class="big">' + fmt(n.value) + '</span>' +
        Math.round((n.value / total) * 100) + '% of all money in ' + what + '.'
    }
    tip.innerHTML = html
    tip.hidden = false
    if (e) moveTip(e)
    else {
      var p = shown.pos[target.node]
      placeTip(p.x + 24, p.y + p.h / 2)
    }
  }

  function moveTip(e) {
    var box = canvas.getBoundingClientRect()
    placeTip(e.clientX - box.left + 16, e.clientY - box.top + 16)
  }

  function placeTip(x, y) {
    var cw = canvas.clientWidth, ch = canvas.clientHeight
    var tw = tip.offsetWidth, th = tip.offsetHeight
    if (x + tw > cw) x = Math.max(0, x - tw - 32)
    if (y + th > ch) y = Math.max(0, ch - th)
    tip.style.left = x + 'px'
    tip.style.top = y + 'px'
  }

  function clear() {
    for (var id in refs.links) refs.links[id].setAttribute('fill-opacity', '0.28')
    for (id in refs.nodes) { refs.nodes[id].style.opacity = ''; refs.labels[id].t.style.opacity = '' }
    tip.hidden = true
  }

  // ---- text, list and table that follow the period ----
  function words() {
    var p = PERIODS[period]
    titleEl.textContent = p.title
    contextEl.textContent = fmt(current.total) + ' came in.'

    groupsEl.textContent = ''
    GROUPS.forEach(function (g) {
      var li = document.createElement('li')
      li.innerHTML = '<span class="sw" style="background:var(' + g.colour + ')"></span>' +
        '<span class="heading"></span><span class="figure"></span><span class="sub"></span>'
      li.children[1].textContent = g.name
      li.children[2].textContent = fmt(current.nodes[g.id].value)
      li.children[3].textContent = g.dests.map(function (d) { return DESTS[d] + ' ' + fmt(p.out[d]) }).join(', ')
      groupsEl.appendChild(li)
    })

    var rows = current.links.filter(function (l) { return l.value > 0 }).map(function (l) {
      return '<tr><td>' + current.nodes[l.from].name + '</td><td>' + current.nodes[l.to].name + '</td><td>' + fmt(l.value) + '</td></tr>'
    }).join('')
    tableEl.innerHTML = '<table><caption class="visually-hidden">' + p.title + '</caption>' +
      '<thead><tr><th scope="col">From</th><th scope="col">To</th><th scope="col">Amount</th></tr></thead><tbody>' + rows + '</tbody></table>'
  }

  function render(animate) {
    var W = Math.round(canvas.clientWidth)
    var nowCompact = W < 560
    var target = layout(current, W, nowCompact)
    if (nowCompact !== compact || !refs) {
      compact = nowCompact
      build()
      shown = null
    }
    if (animate) tween(shown, target)
    else draw(target)
  }

  document.querySelectorAll('.seg [data-period]').forEach(function (b) {
    b.addEventListener('click', function () {
      if (b.dataset.period === period) return
      document.querySelectorAll('.seg [data-period]').forEach(function (o) { o.setAttribute('aria-pressed', String(o === b)) })
      period = b.dataset.period
      current = model(PERIODS[period])
      words()
      render(true)
    })
  })

  tableToggle.addEventListener('click', function () {
    var open = tableEl.hidden
    tableEl.hidden = !open
    tableToggle.setAttribute('aria-expanded', String(open))
    tableToggle.textContent = open ? 'Hide table' : 'View as table'
  })

  var lastW = 0
  new ResizeObserver(function () {
    var W = Math.round(canvas.clientWidth)
    if (W === lastW) return
    lastW = W
    render(false)
  }).observe(canvas)

  words()

  // ---- theme switch and copy button ----
  var themeBtn = document.getElementById('theme')
  function syncThemeLabel() {
    var dark = document.documentElement.dataset.theme === 'dark'
    themeBtn.setAttribute('aria-label', dark ? 'Switch to light mode' : 'Switch to dark mode')
  }
  themeBtn.addEventListener('click', function () {
    var next = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark'
    document.documentElement.dataset.theme = next
    try { localStorage.setItem('njord-theme', next) } catch (e) {}
    syncThemeLabel()
  })
  syncThemeLabel()

  document.querySelectorAll('[data-copy]').forEach(function (copy) {
    copy.addEventListener('click', function () {
      var text = document.getElementById(copy.dataset.copy).innerText
      navigator.clipboard.writeText(text).then(function () {
        copy.textContent = 'Copied'
        setTimeout(function () { copy.textContent = 'Copy' }, 1600)
      }, function () {
        copy.textContent = 'Select the text to copy'
      })
    })
  })

  // ---- currencies: the same accounts in another general currency ----
  // Amounts are whole minor units and rates are integers scaled by 10^8 (GBP for one unit, the
  // rates stored for 30 November), as in Njord itself: no floating point touches the money.
  var fxTable = document.getElementById('fx-table')
  if (fxTable && typeof BigInt === 'function') {
    var SCALE = { GBP: BigInt(100000000), USD: BigInt(81941101), EUR: BigInt(85174684) }
    var formats = {}
    var show = function (minor, ccy, digits) {
      var key = ccy + digits
      if (!formats[key]) formats[key] = new Intl.NumberFormat('en-GB', { style: 'currency', currency: ccy, currencyDisplay: 'narrowSymbol', minimumFractionDigits: digits, maximumFractionDigits: digits })
      var neg = minor < 0
      var abs = neg ? -minor : minor
      if (!digits) abs += BigInt(50) // round to whole units, half up
      var whole = abs / BigInt(100)
      var cents = Number(abs % BigInt(100))
      // A decimal string keeps the figure exact (Intl reads strings as decimals).
      var text = formats[key].format(whole.toString() + (digits ? '.' + (cents < 10 ? '0' : '') + cents : ''))
      return (neg ? '−' : '') + text
    }
    var convert = function (minor, from, to) {
      if (from === to) return minor
      var num = minor * SCALE[from]
      var den = SCALE[to]
      return (num * BigInt(2) + den) / (den * BigInt(2)) // round half up
    }
    var fxRows = fxTable.querySelectorAll('tbody tr')
    var fxTotal = document.getElementById('fx-total')
    var setGeneral = function (general) {
      var total = BigInt(0)
      fxRows.forEach(function (row) {
        var minor = BigInt(row.dataset.minor)
        var own = row.dataset.ccy
        var shown = convert(minor, own, general)
        total += shown
        var cell = row.querySelector('.fx__amt')
        cell.textContent = ''
        var b = document.createElement('b')
        b.textContent = show(shown, general, 2)
        cell.appendChild(b)
        if (own !== general) {
          var sm = document.createElement('small')
          sm.textContent = show(minor, own, 2)
          cell.appendChild(sm)
        }
        row.classList.toggle('is-native', own !== general)
      })
      fxTotal.innerHTML = '<b></b>'
      fxTotal.firstChild.textContent = show(total, general, 0)
    }
    document.querySelectorAll('[data-ccy]').forEach(function (btn) {
      if (btn.tagName !== 'BUTTON') return
      btn.addEventListener('click', function () {
        document.querySelectorAll('button[data-ccy]').forEach(function (o) { o.setAttribute('aria-pressed', String(o === btn)) })
        setGeneral(btn.dataset.ccy)
      })
    })
    setGeneral('GBP')
  }
})()
