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
