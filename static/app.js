/* Shared UI behaviour for every page:
   - Toast notifications (auto-hide, pause on hover/focus, close button, showToast())
   - Notification bell dropdown (open/close, Escape, click outside)
   - "Sealed with love" overlay (click or Escape to dismiss right away)
   - Dismissible monthsary / anniversary banner (stays dismissed for the session)
   - Review forms: pick a star rating before submitting
*/
(function () {
  'use strict';

  var MAX_TOASTS = 4;

  function getStack() {
    var stack = document.getElementById('toasts');
    if (!stack) {
      stack = document.createElement('div');
      stack.className = 'toast-stack';
      stack.id = 'toasts';
      stack.setAttribute('aria-label', 'Notifications');
      document.body.appendChild(stack);
    }
    return stack;
  }

  function dismissToast(t) {
    if (!t || t.classList.contains('leaving')) return;
    if (t._timerId) {
      clearTimeout(t._timerId);
      t._timerId = null;
    }
    t.classList.add('leaving');
    setTimeout(function () {
      if (t.parentNode) t.parentNode.removeChild(t);
    }, 240);
  }

  function setupToast(t, extraDelay) {
    if (!t || t.dataset.ready === '1') return;
    t.dataset.ready = '1';

    var dur = (Number(t.getAttribute('data-duration')) || 5200) + (extraDelay || 0);
    var remaining = dur;
    var startedAt = 0;
    var bar = t.querySelector('.toast-bar');

    if (bar) {
      bar.style.animationDuration = dur + 'ms';
    }

    function schedule() {
      if (t._timerId || t.classList.contains('leaving')) return;
      startedAt = Date.now();
      t._timerId = setTimeout(function () {
        t._timerId = null;
        dismissToast(t);
      }, remaining);
      if (bar) bar.style.animationPlayState = 'running';
    }

    function pause() {
      if (!t._timerId) return;
      clearTimeout(t._timerId);
      t._timerId = null;
      remaining = Math.max(0, remaining - (Date.now() - startedAt));
      if (bar) bar.style.animationPlayState = 'paused';
    }

    t.addEventListener('mouseenter', pause);
    t.addEventListener('mouseleave', function () {
      if (!t.matches(':focus-within')) schedule();
    });
    t.addEventListener('focusin', pause);
    t.addEventListener('focusout', function (e) {
      if (!t.contains(e.relatedTarget) && !t.matches(':hover')) schedule();
    });

    var closeBtn = t.querySelector('.toast-x');
    if (closeBtn) {
      closeBtn.addEventListener('click', function () { dismissToast(t); });
    }

    schedule();
  }

  window.dismissToast = dismissToast;

  window.showToast = function (message, category) {
    var cat = category || 'info';
    if (['success', 'error', 'warning', 'info'].indexOf(cat) === -1) cat = 'info';
    if (!message) return null;

    var stack = getStack();

    // Keep the screen uncluttered: drop the oldest toast if there are too many.
    var live = stack.querySelectorAll('.toast:not(.leaving)');
    while (live.length >= MAX_TOASTS) {
      dismissToast(live[0]);
      live = stack.querySelectorAll('.toast:not(.leaving)');
    }

    var t = document.createElement('div');
    t.className = 'toast toast-' + cat;
    t.setAttribute('role', cat === 'error' ? 'alert' : 'status');
    t.setAttribute('data-duration', cat === 'error' ? '7000' : '5200');

    var ico = document.createElement('span');
    ico.className = 'toast-ico';
    ico.setAttribute('aria-hidden', 'true');
    ico.textContent = cat === 'success' ? '✓' : (cat === 'info' ? 'i' : '!');

    var msg = document.createElement('p');
    msg.className = 'toast-msg';
    msg.textContent = String(message);

    var btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'toast-x';
    btn.setAttribute('aria-label', 'Dismiss notification');
    btn.textContent = '✕';

    var bar = document.createElement('span');
    bar.className = 'toast-bar';
    bar.setAttribute('aria-hidden', 'true');

    t.appendChild(ico);
    t.appendChild(msg);
    t.appendChild(btn);
    t.appendChild(bar);
    stack.appendChild(t);

    setupToast(t, 0);
    return t;
  };

  function init() {
    // 1. Toasts already on the page
    document.querySelectorAll('.toast').forEach(function (t, i) {
      setupToast(t, i * 450);
    });

    // 2. Notification bell
    var bellBtn = document.getElementById('bellBtn');
    var bellPanel = document.getElementById('bellPanel');
    if (bellBtn && bellPanel) {
      function closeBell(restoreFocus) {
        if (bellPanel.hidden) return;
        bellPanel.hidden = true;
        bellBtn.setAttribute('aria-expanded', 'false');
        if (restoreFocus) bellBtn.focus();
      }

      bellBtn.addEventListener('click', function (e) {
        e.stopPropagation();
        var opening = bellPanel.hidden;
        bellPanel.hidden = !opening;
        bellBtn.setAttribute('aria-expanded', opening ? 'true' : 'false');
      });

      document.addEventListener('click', function (e) {
        if (!bellPanel.hidden && !bellPanel.contains(e.target) && e.target !== bellBtn) {
          closeBell(false);
        }
      });

      document.addEventListener('keydown', function (e) {
        if (e.key === 'Escape' || e.key === 'Esc') closeBell(true);
      });
    }

    // 3. "Sealed with love" overlay — dismiss on click, Enter or Escape
    var seal = document.getElementById('sealOverlay');
    if (seal) {
      function closeSeal() {
        if (seal.classList.contains('bye')) return;
        seal.classList.add('bye');
        setTimeout(function () {
          if (seal.parentNode) seal.parentNode.removeChild(seal);
        }, 260);
      }
      seal.addEventListener('click', closeSeal);
      seal.addEventListener('keydown', function (e) {
        if (e.key === 'Escape' || e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          closeSeal();
        }
      });
      document.addEventListener('keydown', function (e) {
        if (e.key === 'Escape' || e.key === 'Esc') closeSeal();
      });
      // Clean it out of the page after its own fade finishes
      setTimeout(function () {
        if (seal.parentNode && !seal.classList.contains('bye')) closeSeal();
      }, 1900);
    }

    // 4. Occasion banner — can be closed and remembered for this browser session
    var banner = document.querySelector('.banner[data-banner-key]');
    if (banner) {
      var key = 'bannerHidden:' + new Date().toDateString() + ':' + banner.getAttribute('data-banner-key');
      try {
        if (sessionStorage.getItem(key) === '1') {
          banner.hidden = true;
        }
      } catch (e) {}
      var bx = banner.querySelector('.banner-x');
      if (bx) {
        bx.addEventListener('click', function () {
          banner.hidden = true;
          try { sessionStorage.setItem(key, '1'); } catch (e) {}
        });
      }
    }

    // 5. Review forms: a star rating is required — catch it before losing the comment
    document.addEventListener('submit', function (e) {
      var form = e.target;
      if (!form || !form.classList || !form.classList.contains('rev-form')) return;
      if (e.submitter && e.submitter.formNoValidate) return;
      if (form.querySelector('input[name="rating"]:checked')) return;

      e.preventDefault();
      var rate = form.querySelector('.rate');
      if (rate) {
        rate.classList.remove('need');
        void rate.offsetWidth;
        rate.classList.add('need');
        var firstInput = rate.querySelector('input[name="rating"]');
        if (firstInput) firstInput.focus();
      }
      window.showToast('Pick a star rating first (1 to 5 stars).', 'warning');
    });

    document.addEventListener('change', function (e) {
      if (e.target && e.target.name === 'rating') {
        var rate = e.target.closest ? e.target.closest('.rate') : null;
        if (rate) rate.classList.remove('need');
      }
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
