(() => {
  // Mobile navigation toggle
  const toggle = document.querySelector('.nav-toggle')
  if (toggle) {
    toggle.addEventListener('click', () => {
      const open = !document.body.classList.contains('nav-open')
      document.body.classList.toggle('nav-open', open)
      toggle.setAttribute('aria-expanded', open ? 'true' : 'false')
    })

    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && document.body.classList.contains('nav-open')) {
        document.body.classList.remove('nav-open')
        toggle.setAttribute('aria-expanded', 'false')
      }
    })
  }

  // Highlight active primary nav and docs sidebar links based on current pathname
  const path = window.location.pathname.replace(/\/+$/, '') || '/'
  document.querySelectorAll('.site-nav a').forEach((a) => {
    const href = (a.getAttribute('href') || '').replace(/\/+$/, '') || '/'
    if (href !== '/' && (path === href || path.startsWith(href + '/'))) {
      a.classList.add('is-active')
    }
  })
  document.querySelectorAll('.docs-sidebar a').forEach((a) => {
    const href = (a.getAttribute('href') || '').replace(/\/+$/, '') || '/'
    if (path === href) {
      a.classList.add('is-active')
      a.setAttribute('aria-current', 'page')
    }
  })

  // Fallback client-side TOC for Markdown-synced docs pages when server-side {{ component("toc") }} has no Tiptap JSON headings
  const tocAside = document.querySelector('.docs-toc')
  if (tocAside && !tocAside.querySelector('.td-c-toc')) {
    const headings = Array.from(document.querySelectorAll('.docs-article .entry-content h2, .docs-article .entry-content h3'))
    if (headings.length > 0) {
      const seenIds = new Set()
      const slugify = (text) => {
        const base = text
          .toLowerCase()
          .trim()
          .replace(/[^a-z0-9\s-]/g, '')
          .replace(/\s+/g, '-')
          .replace(/-+/g, '-')
          .replace(/^-|-$/g, '') || 'section'
        let candidate = base
        let n = 2
        while (seenIds.has(candidate) || document.getElementById(candidate)) {
          candidate = `${base}-${n++}`
        }
        seenIds.add(candidate)
        return candidate
      }

      const nav = document.createElement('nav')
      nav.className = 'td-c-toc'
      nav.setAttribute('aria-label', 'On this page')

      const title = document.createElement('p')
      title.className = 'td-c-toc-title'
      title.textContent = 'On this page'
      nav.appendChild(title)

      const list = document.createElement('ol')
      list.className = 'td-c-toc-list'

      headings.forEach((h) => {
        const label = (h.textContent || '').trim()
        if (!label) return
        if (!h.id) {
          h.id = slugify(label)
        } else {
          seenIds.add(h.id)
        }
        const level = h.tagName === 'H3' ? 3 : 2
        const li = document.createElement('li')
        li.className = `td-c-toc-item td-c-toc-level-${level}`
        const link = document.createElement('a')
        link.href = `#${h.id}`
        link.textContent = label
        li.appendChild(link)
        list.appendChild(li)
      })

      if (list.children.length > 0) {
        nav.appendChild(list)
        tocAside.appendChild(nav)
      }
    }
  }

  // Copy helper
  const bindCopy = (btn, getText) => {
    btn.addEventListener('click', async () => {
      const text = getText().trim()
      if (!text) return
      try {
        await navigator.clipboard.writeText(text)
        const prev = btn.textContent
        btn.textContent = 'Copied'
        btn.classList.add('is-copied')
        setTimeout(() => {
          btn.textContent = prev
          btn.classList.remove('is-copied')
        }, 1800)
      } catch (_) {
        // Clipboard API unavailable
      }
    })
  }

  // Bind explicit data-copy buttons (e.g. Docker one-liner card)
  document.querySelectorAll('[data-copy-target]').forEach((btn) => {
    const target = document.getElementById(btn.getAttribute('data-copy-target'))
    if (target) {
      bindCopy(btn, () => target.textContent || '')
    }
  })

  // Auto-attach Copy buttons to fenced code blocks inside docs and blog posts
  document.querySelectorAll('.entry-content pre').forEach((pre) => {
    if (pre.parentElement && pre.parentElement.classList.contains('code-block-wrap')) return
    const wrap = document.createElement('div')
    wrap.className = 'code-block-wrap'
    pre.parentNode.insertBefore(wrap, pre)
    wrap.appendChild(pre)

    const btn = document.createElement('button')
    btn.type = 'button'
    btn.className = 'copy-btn'
    btn.textContent = 'Copy'
    btn.setAttribute('aria-label', 'Copy code snippet')
    wrap.appendChild(btn)
    bindCopy(btn, () => pre.textContent || '')
  })
})()
