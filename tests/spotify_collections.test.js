/* Run against the prepared stylesheet and adapter in an isolated frame.
   No account data, playback, uploads or remote artwork are involved. */
(async () => {
    const [theme, css] = await Promise.all(['/monet-theme.js', '/monet.css'].map(path => fetch(path).then(r => r.text())));
    const frame = document.createElement('iframe');
    frame.style.cssText = 'position:fixed;left:-10000px;top:0;width:1140px;height:740px;border:0';
    document.body.append(frame);
    const checks = [];
    const check = (name, value) => { if (!value) throw Error(name); checks.push(name); };
    const settle = () => new Promise(resolve => setTimeout(resolve, 100));
    try {
        const win = frame.contentWindow, doc = frame.contentDocument;
        doc.documentElement.dataset.monetSpotify = '1';
        doc.head.innerHTML = '<style>' + css + '</style>';
        doc.body.style.margin = '0';
        // Use the local painting for decoded artwork in this frame only.
        const source = Object.getOwnPropertyDescriptor(win.HTMLImageElement.prototype, 'src');
        Object.defineProperty(win.HTMLImageElement.prototype, 'src', {...source,
            get() { return this.dataset.requested || source.get.call(this); }, set(value) {
            this.dataset.requested = value;
            source.set.call(this, location.protocol === 'file:' ? './monet-mist.jpg' : '/monet-mist.jpg');
        }});
        win.HTMLImageElement.prototype.decode = function() {
            win.decodes = (win.decodes || 0) + 1;
            return new Promise((resolve, reject) => {
                win.pending = this.src; win.decoded = resolve; win.failed = reject;
            });
        };
        win.eval(`const find = (id, parent = document) => parent.querySelector('[data-testid="'+id+'"]');
            const setData = (node,key,value) => { if(node) node.dataset[key]=value; };
            const propsFor = (node,key) => node[key];
            const artistInfo = async () => window.noPhoto ? null : ({visuals: {headerImage: {sources: [
                {url:window.photoURL || 'https://i.scdn.co/image/artist',width:960,height:540}
            ]}}});
            const nativeAPI = () => ({async getContents() {
                window.loads++;
                if (window.unavailable) throw Error('Offline');
                if (window.empty) return {totalLength: 0, items: []};
                return {totalLength: 1, items: [{artists:[{uri:'spotify:artist:1', name:'Artist'}]}]};
            }});
            ${theme.slice(theme.indexOf('    const element ='), theme.indexOf('    async function playPersonal('))}
            ${theme.slice(theme.indexOf('    function artworkAccent('), theme.indexOf('    const artistPhotoCrops ='))}
            ${theme.slice(theme.indexOf('    function collectionImage('), theme.indexOf('    let notchMedia ='))}
            window.checkCollection = syncCollection;
            window.cold = () => { recentArtwork.clear(); retainedPixels = 0; recentPlaylists.clear(); };`);
        for (const editorial of [false, true]) {
            win.cold();
            const type = editorial ? 'Discover' : 'Personal';
            const title = '<div class="contentSpacing"><div><span data-testid="playlist-image">Cover</span></div>'
                + '<div><h1 data-testid="entityTitle">' + type + ' playlist</h1></div></div>';
            doc.body.innerHTML = '<section data-testid="playlist-page" data-test-uri="spotify:playlist:1"><header>'
                + (editorial ? '<div>' + title + '</div>' : title) + '</header><div><div><button data-testid="action-bar">Play</button></div>'
                + '<div class="contentSpacing"><div data-testid="playlist-tracklist">Tracks</div></div></div></section>';
            win.loads = 0;
            const page = doc.querySelector('section'), action = doc.querySelector('button');
            // Exercise both the route and action bar sources of playlist metadata.
            const owner = editorial ? action : page;
            owner.playlist = {metadata: {uri: page.dataset.testUri, images: [{width: 640,
                url: editorial ? 'https://image-cdn-ak.spotifycdn.com/image/example' : 'spotify:mosaic:AB:cd'}]}};
            const nativeArt = page.querySelector('[data-testid="playlist-image"]');
            if (editorial) frame.style.width = '620px';
            win.checkCollection();
            check(type + ' picks the correct layout before its first frame', editorial
                ? page.dataset.monetCollection === 'compact' && nativeArt.offsetWidth
                : page.dataset.monetCollection === 'wide' && !nativeArt.offsetWidth);
            const firstBox = page.querySelector('header').getBoundingClientRect();
            await settle();
            const settled = page.querySelector('header').getBoundingClientRect();
            check(type + ' header never resizes after the initial observation',
                firstBox.width === settled.width && firstBox.height === settled.height);
            if (editorial) {
                check('Opening compact keeps the native cover without fetching credits', nativeArt.offsetWidth && !win.loads);
                frame.style.width = '1140px'; await settle();
            }
            win.checkCollection();
            const header = page.querySelector('header'), art = header.querySelector('.monet-playlist-photo');
            const aside = page.querySelector('.monet-album-aside');
            check(type + ' uses a two-column layout', page.dataset.monetCollection === 'wide'
                && header.getBoundingClientRect().right < aside.getBoundingClientRect().left);
            check(type + ' has a noninteractive backdrop behind the title', art
                && win.getComputedStyle(art).pointerEvents === 'none' && art.offsetHeight >= 176);
            const artistURL = 'https://i.scdn.co/image/artist';
            const coverURL = owner.playlist.metadata.images[0].url;
            check(type + ' keeps the cover in the sidebar while the artist photo decodes',
                !art.firstChild && win.pending === artistURL && aside.querySelector('.monet-album-cover').src === coverURL);
            if (!editorial) {
                const top = action.getBoundingClientRect().top;
                win.decoded(); await settle();
                check('The banner reveals one artist photo without moving controls',
                    art.childElementCount === 1 && art.firstChild.src === artistURL && action.getBoundingClientRect().top === top);
                for (const [width, height] of [[696, 233], [1229, 231]]) {
                    header.style.width = width + 'px';
                    header.style.setProperty('min-height', height + 'px', 'important');
                    await settle();
                    const image = art.firstChild, style = win.getComputedStyle(image);
                    check(width + 'px banner fits the whole image against the right edge',
                        style.objectFit === 'contain' && Math.abs(image.getBoundingClientRect().right - art.getBoundingClientRect().right) < 1
                        && image.offsetHeight === art.offsetHeight && image.offsetWidth <= width * .56 + 1);
                }
                header.style.cssText = '';
                const cover = aside.querySelector('.monet-album-cover');
                const image = art.firstChild;
                frame.style.height = '1200px';
                for (const width of [1920,3840]) {
                    frame.style.width = width + 'px';
                    await settle();
                    const box = cover.getBoundingClientRect(), banner = art.firstChild.getBoundingClientRect();
                    check(width + 'px keeps the cover square and bounded',
                        box.width > 0 && box.width <= 336 && Math.abs(box.width - box.height) < 1
                        && win.getComputedStyle(cover).objectFit === 'contain');
                    check(width + 'px full screen enlarges the photo while keeping it centered',
                        banner.width > 540 && banner.width <= 800 && banner.height === 336
                        && Math.abs(banner.top + banner.height / 2 - art.getBoundingClientRect().top - art.offsetHeight / 2) < 1
                        && win.getComputedStyle(art.firstChild).objectFit === 'contain');
                }
                // Match the reported photo proportions with a local test image.
                const sample = async (width, height) => {
                    source.set.call(image, 'data:image/svg+xml,' + encodeURIComponent(
                        '<svg xmlns="http://www.w3.org/2000/svg" width="' + width + '" height="' + height + '"></svg>'));
                    await settle();
                };
                frame.style.width = '1920px';
                await sample(678,466);
                check('The reported photo fills nearly a third of a 1512px banner with both edges intact',
                    art.offsetWidth === 1512 && image.offsetWidth >= 488 && image.offsetHeight === 336
                    && Math.abs(image.offsetWidth / image.offsetHeight - 678 / 466) < .005);
                page.style.width = '1140px'; await settle();
                check('The open sidebars reduce banner height without another artwork request',
                    art.offsetHeight >= 220 && art.offsetHeight < 244 && win.loads === 1);
                page.style.width = '';
                frame.style.height = '720px'; await settle();
                check('Short windows leave room for tracks', art.offsetHeight <= 245 && image.offsetHeight === art.offsetHeight);
                frame.style.width = '1140px'; frame.style.height = '740px';
                const titleNode = header.querySelector('h1');
                titleNode.textContent = 'A playlist with a long title that wraps onto several lines';
                await sample(1600,672);
                const photoBox = image.getBoundingClientRect(), titleBox = titleNode.getBoundingClientRect();
                check('Wrapped titles stop within the faint edge of a wide photo',
                    titleBox.right < photoBox.left + photoBox.width * .1 && titleBox.bottom < action.getBoundingClientRect().top);
                titleNode.textContent = type + ' playlist';
                await sample(640,640);
                check('Square covers stay square', image.offsetWidth === image.offsetHeight);
            }
            check(type + ' retains controls, cover and artist list', action.isConnected && aside.querySelector('.monet-album-cover')
                && aside.textContent.includes('Artist') && win.loads === 1);
            frame.style.width = '620px'; await settle();
            check(type + ' compact keeps native controls and hides the sidebar', !aside.offsetWidth
                && action.offsetWidth && page.dataset.monetCollection === 'compact');
            check(type + ' compact shows only the native cover', nativeArt.offsetWidth && !art.firstChild?.offsetWidth);
            frame.style.width = '1140px'; await settle();
            check(type + ' resize does not refetch the playlist', win.loads === 1);
            check(type + ' resize does not swap the banner for a cover', editorial ? !art.firstChild : art.firstChild.src === artistURL);
            page.dataset.testUri = 'spotify:playlist:2';
            win.checkCollection();
            check(type + ' clears previous artwork on a reused route', !art.isConnected && !aside.isConnected);
            check(type + ' preserves its wide header during the route handoff',
                page.dataset.monetCollection === 'wide' && !nativeArt.offsetWidth);
            if (editorial) {
                win.decoded(); await settle();
                check('Late photos cannot update a closed playlist', !art.firstChild);
                for (const reason of ['failed', 'empty', 'noPhoto', 'unavailable']) {
                    win.cold();
                    win.pending = null;
                    if (reason !== 'failed') win[reason] = true;
                    page.dataset.testUri = owner.playlist.metadata.uri = 'spotify:playlist:' + reason;
                    win.checkCollection(); await settle();
                    const banner = header.querySelector('.monet-playlist-photo');
                    if (reason === 'failed') {
                        check('First attempt decodes only the artist photo', !banner.firstChild && win.pending === artistURL);
                        win.failed(); await settle();
                    }
                    check(reason + ' waits for the fallback cover to decode', !banner.firstChild && win.pending === coverURL);
                    win.decoded(); await settle();
                    check(reason + ' reveals the cover once', banner.childElementCount === 1 && banner.firstChild.src === coverURL);
                    if (reason !== 'failed') win[reason] = false;
                }
            }
        }
        for (const type of ['Album', 'EP']) {
            win.cold();
            win.pending = null;
            doc.body.innerHTML = '<section data-testid="album-page" data-test-uri="spotify:album:one"><header>'
                + '<div class="contentSpacing"><button><img></button><div><h1 data-testid="entityTitle">' + type + '</h1></div></div></header>'
                + '<div><button data-testid="action-bar">Play</button></div><div class="contentSpacing"><div data-testid="track-list">Tracks</div></div></section>';
            const page = doc.querySelector('section');
            page.album = {uri: page.dataset.testUri, images: [{width:640,url:'https://i.scdn.co/image/cover'}],
                artists:[{uri:'spotify:artist:one',name:'Artist'}],items:[]};
            win.checkCollection(); await settle();
            const banner = page.querySelector('.monet-playlist-photo');
            check(type + ' warms the album artist without a cover flash', !banner.firstChild && win.pending === 'https://i.scdn.co/image/artist');
            win.decoded(); await settle();
            check(type + ' uses the artist header and keeps its square cover',
                banner.firstChild.src === win.pending && page.querySelector('.monet-album-cover').src === page.album.images[0].url);
            frame.style.width = '1920px'; frame.style.height = '1200px'; await settle();
            check(type + ' keeps the original banner size on wide screens',
                banner.offsetHeight === 244 && banner.firstChild.offsetWidth <= 540);
            frame.style.width = '1140px'; frame.style.height = '740px'; await settle();
            let enlarged = false;
            page.querySelector('header button').onclick = () => { enlarged = true; };
            page.querySelector('.monet-album-enlarge').click();
            check(type + ' native enlarge still works', enlarged);
        }
        win.cold();
        win.loads = win.decodes = 0;
        const one = 'spotify:playlist:first', two = 'spotify:playlist:second';
        doc.body.innerHTML = '<section data-testid="playlist-page" data-test-uri="' + one + '">'
            + '<header style="transition:height .5s"><div><div class="contentSpacing" style="height:395px;min-height:395px;transition:height .5s">'
            + '<div><span data-testid="playlist-image">Cover</span></div><div><h1 data-testid="entityTitle">Playlist</h1></div></div></div></header>'
            + '<div class="wrapper"></div></section>';
        const page = doc.querySelector('section'), hero = page.querySelector('header');
        const banner = () => hero.querySelector('.monet-playlist-photo img');
        const current = uri => {
            page.dataset.testUri = uri;
            page.playlist = {metadata:{uri,totalLength:1,images:[{width:640,url:'spotify:image:cover'}]}};
            win.photoURL = 'https://i.scdn.co/image/' + uri.split(':')[2];
        };
        win.checkCollection();
        const initial = hero.getBoundingClientRect();
        check('A late toolbar and track list already have the final header geometry',
            initial.height < 300 && initial.width < frame.clientWidth - 220
            && !win.getComputedStyle(hero).transitionProperty.includes('height')
            && !win.getComputedStyle(hero.querySelector('.contentSpacing')).transitionProperty.includes('height'));
        current(one);
        page.querySelector('.wrapper').innerHTML = '<div><button data-testid="action-bar">Play</button></div>';
        win.checkCollection();
        const playTop = () => page.querySelector('button').getBoundingClientRect().top;
        const start = playTop();
        page.querySelector('.wrapper').insertAdjacentHTML('beforeend', '<div class="contentSpacing"><div data-testid="playlist-tracklist">Tracks</div></div>');
        win.checkCollection();
        await settle(); win.decoded(); await settle();
        check('The title, controls and tracks keep their position through hydration',
            initial.height === hero.getBoundingClientRect().height && start === playTop() && win.loads === 1 && banner()?.src === win.photoURL);
        current(two);
        await settle();
        check('URI-only navigation removes the old banner before the next decode', !banner() && win.pending === win.photoURL && win.loads === 2);
        const late = win.decoded;
        current(one);
        await settle();
        check('Back reuses the ranking and decoded banner without a new fade',
            banner()?.src === win.photoURL && win.loads === 2 && win.decodes === 2
            && win.getComputedStyle(banner()).animationName === 'none' && playTop() === start);
        late(); await settle();
        check('A slower intervening visit cannot replace the restored artwork', banner()?.src === win.photoURL);
        page.playlist.metadata.totalLength = 2;
        win.checkCollection(); await settle();
        check('Editing a playlist refreshes its artist ranking', win.loads === 3);
        page.playlist.metadata.revision = 'another';
        win.checkCollection(); await settle();
        check('Changing revision at equal length refreshes credits but keeps the decoded picture', win.loads === 4 && win.decodes === 2);
        current('spotify:playlist:latephoto');
        await settle();
        const outstanding = win.decoded;
        const pendingReads = win.loads, pendingDecodes = win.decodes;
        win.MonetPerformance = {mode: 'efficiency'};
        win.checkCollection();
        outstanding(); await settle();
        check('Efficiency restores the native controls and ignores a pending banner',
            !page.querySelector('.monet-album-aside, .monet-playlist-photo') && !page.dataset.monetCollection
            && page.querySelector('[data-testid=action-bar]').offsetWidth);
        current('spotify:playlist:quiet'); win.checkCollection(); await settle();
        check('Switching playlists in efficiency skips metadata scans and image decodes',
            pendingReads === win.loads && pendingDecodes === win.decodes && !page.querySelector('.monet-playlist-photo'));
        win.MonetPerformance.mode = 'full';
        win.checkCollection(); await settle(); win.decoded(); await settle();
        check('Disabling efficiency resumes the current playlist', banner()?.src === win.photoURL && win.loads === pendingReads + 1);
        return {passed: checks.length, checks};
    } finally { frame.remove(); }
})();
