/* Run the prepared theme with an isolated settings store and native-style
   panel mounts. No Spotify preferences, playback or account data are used. */
(async () => {
    const [theme, policy, css] = await Promise.all(['monet-theme.js', 'monet-performance.js', 'monet.css']
        .map(name => fetch('/' + name).then(r => r.text())));
    const slots = [...css.matchAll(/:is\(\.([\w-]+)\)\[data-monet-right-collapsed='true'\] > :is\(\.([\w-]+)\)/g)];
    const frame = document.createElement('iframe');
    frame.style.cssText = 'position:fixed;top:0;left:0;width:1180px;height:740px;border:0;pointer-events:none;opacity:0';
    document.body.append(frame);
    const checks = [];
    const check = (name, value) => { if (!value) throw Error(name); checks.push(name); };
    const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
    try {
        const win = frame.contentWindow, doc = frame.contentDocument;
        const get = selector => doc.querySelector(selector);
        const style = node => win.getComputedStyle(node);
        const store = new Map(), errors = [];
        win.addEventListener('error', event => errors.push(event.message));
        Object.defineProperty(win, 'localStorage', {value: {getItem: k => store.get(k), setItem: (k,v) => store.set(k,v)}});
        Object.defineProperty(win.navigator, 'hardwareConcurrency', {value: 12});
        Object.defineProperty(win.navigator, 'deviceMemory', {value: 8});
        const media = win.matchMedia.bind(win), motion = new win.EventTarget();
        motion.matches = false;
        win.matchMedia = query => query.includes('reduced-motion') ? motion : media(query);
        doc.head.innerHTML = '<style>body{margin:0} .shell{display:grid;grid-template:"global-nav global-nav" 42px "main-view right-sidebar" 1fr / 1fr auto}'
            + 'main{grid-area:main-view;overflow:auto;display:flex;flex-direction:column}.sidebar{grid-area:right-sidebar;display:flex;width:347px;box-sizing:border-box}'
            + 'header{grid-area:global-nav} [data-testid=settings-page]{display:flex;flex-direction:column;margin:0 auto}'
            + '.demo{animation:test 10s infinite;transition:opacity 1s;will-change:transform;backdrop-filter:blur(8px)}'
            + '@keyframes test{from{opacity:.5}}</style><style>' + css + '</style>';
        doc.body.innerHTML = '<div class="shell ' + slots[0][1] + '" data-right-sidebar-hidden="false">'
            + '<header><button data-testid="user-widget-link">Profile</button></header>'
            + '<main class="main-view-container ' + slots[1][2] + '"><section data-testid="settings-page">'
            + '<div><h1>Settings</h1><input type="search"></div><div><h2>Playback</h2></div></section>'
            + '<div class="demo"><div data-monet-artist-backdrop></div><img class="monet-lyrics-art">'
            + '<div data-testid="home-page"><div data-testid="grid-container"><div data-carousel-item><img></div></div></div>'
            + '<button data-testid="cover-art-button"><img data-testid="cover-art-image"></button>'
            + '<button id="now"><img width="14" height="14" alt="" src="/images/equaliser-animated-green.gif"></button></div></main>'
            + '<div class="sidebar ' + slots[0][2] + '"><div><aside id="Desktop_PanelContainer_Id" tabindex="-1">'
            + '<button>Queue</button></aside></div><button id="native" aria-label="Show sidebar"></button></div></div>';
        // Keep the fixture independent of any running desktop bridge.
        win.fetch = async () => new win.Response(null, {status: 404});
        win.eval(policy);
        win.eval(theme);
        await wait(90);
        const sidebar = get('.sidebar'), panel = get('aside'), opener = get('[data-monet-sidebar-open]');
        const toggle = get('#monet-efficiency'), main = get('main'), search = get('input[type=search]');
        const close = () => { panel.parentElement.inert = true; };
        get('#native').onclick = () => { panel.parentElement.inert = false; };
        check('No startup motion', !sidebar.getAnimations().length && opener.hidden);
        check('Single Monet section with manual switch initially off', toggle?.getAttribute('role') === 'switch' && !toggle.checked
            && toggle.labels[0].textContent === 'Full efficiency' && doc.querySelectorAll('.monet-efficiency').length === 1);
        const width = main.offsetWidth, originalBox = sidebar.getBoundingClientRect();
        close(); await Promise.resolve();
        const exit = sidebar.getAnimations()[0];
        check('Native close releases column and keeps a noninteractive panel at its original width',
            exit && !opener.hidden && sidebar.offsetWidth === 347 && style(sidebar).pointerEvents === 'none' && main.offsetWidth > width);
        const overlay = sidebar.getBoundingClientRect();
        check('No jump when the sidebar leaves the grid', Math.abs(overlay.x - originalBox.x) < 1
            && overlay.y === originalBox.y && overlay.height === originalBox.height && style(panel).visibility === 'visible');
        exit.currentTime = 80;
        check('Exit is a slide with fade', style(sidebar).transform !== 'none' && Number(style(sidebar).opacity) < 1);
        opener.click(); await Promise.resolve();
        await exit.ready;
        check('Quick reopen reverses the existing slide', sidebar.getAnimations()[0] === exit && exit.playbackRate < 0);
        await wait(300);
        check('Focus and restored size survive reversal', doc.activeElement === panel && main.offsetWidth === width
            && !sidebar.hasAttribute('data-monet-sidebar-exit') && !sidebar.getAnimations().length);
        close(); await wait(300);
        check('Settled close gives back the full column', sidebar.offsetWidth === 0 && !opener.hidden && main.offsetWidth > width);
        opener.click(); await Promise.resolve();
        check('Reopening slides in', sidebar.getAnimations().length === 1 && main.offsetWidth === width);
        toggle.labels[0].click();
        check('Switch cancels ongoing motion immediately', win.MonetPerformance.mode === 'efficiency'
            && !sidebar.getAnimations().length && store.size === 1);
        close(); await Promise.resolve();
        check('Efficiency closes instantly', !sidebar.getAnimations().length && !sidebar.offsetWidth);
        opener.click(); await Promise.resolve();
        check('Efficiency reopens instantly', !sidebar.getAnimations().length && sidebar.offsetWidth === 347);
        const demo = style(get('.demo'));
        check('No wallpaper, motion, blur or idle layer hints', style(doc.body).backgroundImage === 'none'
            && demo.animationName === 'none' && demo.transitionDuration === '0s' && demo.backdropFilter === 'none' && demo.willChange === 'auto');
        check('Decorative images off, player controls and small cover retained',
            ['[data-monet-artist-backdrop]', '.monet-lyrics-art', '[data-carousel-item] img'].every(s => style(get(s)).display === 'none')
            && style(get('[data-testid=cover-art-image]')).display !== 'none' && get('[data-testid=cover-art-button]').offsetWidth);
        const indicator = get('#now img');
        for (const color of ['green', 'white']) {
            indicator.src = '/images/equaliser-animated-' + color + '.gif';
            check(color + ' playing icon uses the native still at its original size',
                style(indicator).content.includes('/images/equaliser-' + color + '.svg')
                && indicator.offsetWidth === 14 && indicator.offsetHeight === 14 && indicator.parentElement === get('#now'));
        }
        indicator.src = '/images/album.gif';
        check('Reused image nodes still show unrelated covers', style(indicator).content === 'normal');
        indicator.src = '/images/equaliser-animated-green.gif';
        close(); await Promise.resolve();
        frame.style.width = '344px';
        await wait(70);
        for (const light of ['mist','smoke']) {
            doc.documentElement.dataset.monetLight = light;
            check(light + ' narrow setting fits', toggle.offsetWidth === 44 && toggle.offsetHeight === 24
                && get('.monet-efficiency').scrollWidth <= get('.monet-efficiency').clientWidth);
        }
        const battery = get('#monet-battery-efficiency');
        check('Battery switch fits at narrow width and defaults off', battery?.offsetWidth === 44 && !battery.checked
            && battery.labels[0].textContent === 'Full efficiency on battery');
        for (const query of ['equalizer','efficiency','battery','']) {
            search.value = query; search.dispatchEvent(new win.Event('input', {bubbles:true}));
            check('Search ' + query, !!get('.monet-efficiency').offsetWidth === (query !== 'equalizer'));
        }
        toggle.click();
        await wait(110);
        check('Switching off restores decoration', win.MonetPerformance.mode === 'full'
            && style(doc.body).backgroundImage !== 'none' && demo.animationName === 'test');
        check('Switching off restores the animated indicator', style(indicator).content === 'normal'
            && indicator.src.endsWith('/images/equaliser-animated-green.gif'));
        win.MonetPerformance.setPowerSource(true);
        battery.click();
        check('Automatic efficiency leaves the manual switch off', battery.checked && !toggle.checked
            && win.MonetPerformance.reason === 'battery' && !get('#monet-battery-status').hidden);
        win.MonetPerformance.setPowerSource(false);
        check('Connecting power restores full visuals and keeps the opt-in', battery.checked && !toggle.checked
            && win.MonetPerformance.mode === 'full' && get('#monet-battery-status').hidden);
        battery.click();
        opener.click(); await Promise.resolve();
        motion.matches = true;
        motion.dispatchEvent(new win.Event('change'));
        check('System reduced motion cancels an active slide', !sidebar.getAnimations().length);
        close(); await Promise.resolve();
        check('System reduced motion also skips slide', !sidebar.getAnimations().length && !sidebar.offsetWidth);
        check('Theme ran without uncaught errors ' + errors.join(', '), !errors.length);
        return {passed: checks.length, checks};
    } finally { frame.remove(); }
})();
