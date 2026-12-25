/* Exercise the prepared artist, player and palette code without account data. */
(async () => {
    const [theme, css] = await Promise.all(['/monet-theme.js','/monet.css'].map(p => fetch(p).then(r => r.text())));
    const frame = document.createElement('iframe');
    frame.style.cssText = 'position:fixed;left:-10000px;top:0;width:1650px;height:850px;border:0';
    document.body.append(frame);
    const checks = [];
    const check = (name, value) => { if (!value) throw Error(name); checks.push(name); };
    const settle = () => new Promise(resolve => setTimeout(resolve, 40));
    const box = node => node.getBoundingClientRect();
    const palette = node => node.style.getPropertyValue('--monet-art-color');
    try {
        const win = frame.contentWindow, doc = frame.contentDocument, root = doc.documentElement;
        root.dataset.monetSpotify = '1';
        doc.head.innerHTML = '<style>' + css + `
            body {margin:0} .native-row { display:grid; grid-template-columns:16px minmax(0,4fr) minmax(0,var(--var1-max-width,2fr)) minmax(120px,var(--last-max-width,1fr)); gap:16px; padding:0 16px }
            [data-testid=cover-art-button] > div {width:56px;height:56px}
            [data-testid=cover-art-image] {width:100%;height:100%}
        </style>`;
        doc.body.innerHTML = `
            <section data-monet-artist-view="overview" data-monet-artist-artwork="1">
                <nav class="monet-artist-tabs"><button aria-current="true">Overview</button><button>Albums</button></nav>
                <div data-monet-artist-content>
                    <div class="monet-personal" data-monet-artist-section="overview" data-monet-has-tracks="true">
                        <h2>Most listened to by you</h2><p class="monet-personal-note">Your top songs</p>
                        <ol class="monet-personal-tracks"><li class="monet-personal-track"><button>1</button>
                            <div class="monet-personal-song"><div class="monet-personal-art"></div><div class="monet-personal-title"><a>Very long track name repeated many times to fill the whole row</a></div></div>
                            <span class="monet-track-plays">2,501,456,321</span><span class="monet-track-duration"><button class="monet-personal-add"></button>12:34</span>
                        </li></ol>
                    </div>
                    <section data-monet-artist-section="overview" id="popular"><h2>Popular</h2>
                        <div data-testid="track-list" aria-colcount="4"><div class="native-row">
                            <span>1</span><span>Song</span><span>1,500,000,000</span><span>2:18</span>
                        </div></div>
                    </section>
                    <div data-monet-artist-section="more">Other releases</div>
                </div>
            </section>
            <div class="NowPlayingView" style="padding:16px;width:280px"><div data-testid="cover-art-slot"></div></div>
            <div data-testid="now-playing-bar" data-monet-player>
                <div data-monet-player-row>
                    <div data-monet-track><div data-testid="now-playing-widget">
                        <button data-testid="cover-art-button"><div><div aria-hidden="true" style="width:56px;height:56px"><img data-testid="cover-art-image"></div></div></button>
                    </div></div>
                    <div data-monet-transport><div data-testid="player-controls">
                        <div data-testid="general-controls">
                            <button data-testid="control-button-playpause" data-encore-id="buttonPrimary"><span>Play</span></button>
                        </div>
                        <div><span data-testid="playback-position">0:52</span></div>
                    </div></div>
                    <div data-monet-player-tools><div><div data-testid="volume-bar">Volume</div></div></div>
                </div>
            </div>`;
        win.eval(`${theme.slice(theme.indexOf('    function artworkAccent('), theme.indexOf('    const artistPhotoCrops ='))}
            ${theme.slice(theme.indexOf('    function collectionImage('),theme.indexOf('    function playlistPhoto('))}
            window.syncColors = syncPlayingArtwork; window.swatches = coverAccents;`);
        const get = selector => doc.querySelector(selector);
        const page = get('[data-monet-artist-view]'), personal = get('.monet-personal'), popular = get('#popular');
        const row = get('.monet-personal-track'), plays = get('.monet-track-plays'), time = get('.monet-track-duration');
        const native = get('.native-row');
        const style = node => win.getComputedStyle(node);
        const tab = get('.monet-artist-tabs button[aria-current]'), play = get('[data-testid=control-button-playpause] span');
        const geometry = () => JSON.stringify([tab, row, native, play, time, get('.monet-personal-add')].map(box));
        // Read final colors synchronously without sampling a transition in progress.
        root.dataset.monetPerformance = 'reduced';
        root.dataset.monetLight = 'mist';
        const before = geometry();
        root.dataset.monetLight = 'smoke';
        check('Ember changes no tab, track or transport bounds', geometry() === before);
        check('Ember pairs cream type and muted times with warm charcoal',
            style(page).backgroundColor === 'rgb(33, 30, 27)' && style(doc.body).color === 'rgb(252, 244, 231)'
            && style(time).color === 'rgb(179, 167, 154)');
        check('Ember pairs apricot playback with dark ink and a matching active tab',
            style(play).backgroundColor === 'rgb(255, 186, 135)' && style(play).color === 'rgb(37, 26, 20)'
            && style(tab).color === win.getComputedStyle(tab, '::after').backgroundColor);
        const originalTab = style(tab).color;
        page.style.setProperty('--monet-art-color', 'rgb(62, 116, 223)');
        check('Cover tint reaches active details without recoloring playback',
            style(tab).color !== originalTab && style(play).backgroundColor === 'rgb(255, 186, 135)');
        page.style.removeProperty('--monet-art-color');
        check('No artwork restores the default accent', style(tab).color === originalTab);
        delete root.dataset.monetPerformance;
        check('Wide artist pane pairs both live lists', Math.abs(box(personal).top - box(popular).top) <= 1
            && box(personal).right < box(popular).left && box(personal).width > 580);
        check('Plays sit near durations at either end of the paired lists', box(time).left - box(plays).right <= 18
            && box(native.children[3]).left - box(native.children[2]).left < 150);
        check('Long titles cannot push controls out of the list', row.scrollWidth <= row.clientWidth && plays.scrollWidth <= plays.clientWidth);
        personal.dataset.monetHasTracks = 'false';
        check('No history keeps Popular full width', box(popular).width > 1500 && box(popular).top >= box(personal).bottom);
        personal.dataset.monetHasTracks = 'true';
        page.style.width = '1100px';
        check('Opening sidebars stacks the two lists at the same viewport width', box(popular).top >= box(personal).bottom
            && box(popular).width > 1000);
        page.style.width = '420px';
        check('Small panes put counts below the title and retain Add', box(plays).top >= box(time).bottom
            && box(get('.monet-personal-add')).right <= box(row).right);
        page.dataset.monetArtistView = 'more';
        check('The split view does not leak into More', !personal.offsetWidth && !popular.offsetWidth && get('[data-monet-artist-section=more]').offsetWidth);
        const widget = get('[data-testid=now-playing-widget]'), bar = get('[data-monet-player]'), panel = get('.NowPlayingView');
        const image = widget.querySelector('img'), cover = get('[data-testid=cover-art-slot]');
        const swatch = fill => 'data:image/svg+xml,' + encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64"><rect width="64" height="64" fill="'+fill+'"/></svg>');
        win.syncColors(widget,bar,panel);
        image.src = swatch('#3e74df'); await image.decode(); await settle();
        check('Loaded artwork colors the bar and panel', palette(bar) === 'rgb(62, 116, 223)' && palette(panel) === palette(bar));
        check('Larger cover fits its bar', box(image).width === 66 && box(image).height === 66 && box(image).bottom <= box(bar).bottom+1);
        check('Side panel cover grows inside available padding', box(cover).width > 280 && box(cover).height === box(cover).width
            && box(cover).left >= box(panel).left && box(cover).right <= box(panel).right);
        const blue = palette(bar);
        const slow = swatch('#00ff00');
        let resume;
        win.swatches.set(slow, new Promise(resolve => { resume = resolve; }));
        image.src = slow; await image.decode(); await settle();
        image.src = swatch('#d44860'); await image.decode(); await settle();
        check('Reused image follows the next song', palette(bar) === 'rgb(212, 72, 96)' && palette(panel) !== blue);
        resume('rgb(0, 255, 0)'); await settle();
        check('A late sample cannot replace the next song color', palette(bar) === 'rgb(212, 72, 96)');
        const replacement = panel.cloneNode(false);
        win.syncColors(widget,bar,replacement);
        check('Opening a new panel inherits only the current track', !palette(panel) && palette(replacement) === palette(bar));
        image.src = swatch('#999999'); await image.decode(); await settle();
        check('Grayscale artwork restores default colors', !palette(bar) && !palette(replacement));
        root.dataset.monetPerformance = 'reduced';
        check('Adaptive reduced mode drops decorative movement', win.getComputedStyle(image).animationName === 'none'
            && win.getComputedStyle(get('.monet-artist-tabs button')).transitionDuration === '0s');
        frame.style.width='850px'; await settle();
        check('Compact player retains the original cover size',box(image).width === 56 && box(image).height === 56);
        win.syncColors(null,null,null);
        image.src = swatch('#ee3040'); await image.decode(); await settle();
        check('Detached widgets cannot recolor a later player', !palette(bar) && !palette(replacement));
        return {passed:checks.length, checks};
    } finally { frame.remove(); }
})();
