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
        // Use the local painting for decoded artwork in this frame only.
        const source = Object.getOwnPropertyDescriptor(win.HTMLImageElement.prototype, 'src');
        Object.defineProperty(win.HTMLImageElement.prototype, 'src', {...source, set(value) {
            this.dataset.requested = value;
            source.set.call(this, location.protocol === 'file:' ? './monet-mist.jpg' : '/monet-mist.jpg');
        }});
        win.HTMLImageElement.prototype.decode = function() {
            return new Promise(resolve => { win.decoded = resolve; });
        };
        win.eval(`const find = (id, parent = document) => parent.querySelector('[data-testid="'+id+'"]');
            const setData = (node,key,value) => { if(node) node.dataset[key]=value; };
            const propsFor = (node,key) => node[key];
            const artistInfo = async () => ({visuals: {headerImage: {sources: [
                {url:'https://i.scdn.co/image/artist',width:960,height:540}
            ]}}});
            const nativeAPI = () => ({async getContents() {
                window.loads++;
                return {totalLength: 1, items: [{artists:[{uri:'spotify:artist:1', name:'Artist'}]}]};
            }});
            ${theme.slice(theme.indexOf('    const element ='), theme.indexOf('    async function playPersonal('))}
            ${theme.slice(theme.indexOf('    function collectionImage('), theme.indexOf('    let notchMedia ='))}
            window.checkCollection = syncCollection;`);
        for (const editorial of [false, true]) {
            const type = editorial ? 'Discover' : 'Personal';
            const title = '<div class="contentSpacing"><div><h1 data-testid="entityTitle">' + type + ' playlist</h1></div></div>';
            doc.body.innerHTML = '<section data-testid="playlist-page" data-test-uri="spotify:playlist:1"><header>'
                + (editorial ? '<div>' + title + '</div>' : title) + '</header><div><div><button data-testid="action-bar">Play</button></div>'
                + '<div class="contentSpacing"><div data-testid="playlist-tracklist">Tracks</div></div></div></section>';
            win.loads = 0;
            const page = doc.querySelector('section'), action = doc.querySelector('button');
            // Exercise both the route and action bar sources of playlist metadata.
            const owner = editorial ? action : page;
            owner.playlist = {metadata: {uri: page.dataset.testUri, images: [{width: 640,
                url: editorial ? 'https://image-cdn-ak.spotifycdn.com/image/example' : 'spotify:mosaic:AB:cd'}]}};
            win.checkCollection(); await settle(); win.checkCollection();
            const header = page.querySelector('header'), art = header.querySelector('.monet-playlist-photo');
            const aside = page.querySelector('.monet-album-aside');
            check(type + ' uses a two-column layout', page.dataset.monetCollection === 'wide'
                && header.getBoundingClientRect().right < aside.getBoundingClientRect().left);
            check(type + ' has a noninteractive photo behind the title', art?.firstChild
                && win.getComputedStyle(art).pointerEvents === 'none' && art.offsetHeight >= 176);
            const fallback = art.firstChild;
            check(type + ' shows the cover while the artist photo decodes',
                fallback.dataset.requested === owner.playlist.metadata.images[0].url);
            if (!editorial) {
                win.decoded(); await settle();
                check('The decoded artist photo replaces the cover without moving controls',
                    art.firstChild.dataset.requested === 'https://i.scdn.co/image/artist' && action.isConnected);
            }
            check(type + ' retains controls, cover and artist list', action.isConnected && aside.querySelector('.monet-album-cover')
                && aside.textContent.includes('Artist') && win.loads === 1);
            frame.style.width = '620px'; await settle();
            check(type + ' compact keeps native controls and hides the sidebar', !aside.offsetWidth
                && action.offsetWidth && page.dataset.monetCollection === 'compact');
            frame.style.width = '1140px'; await settle();
            check(type + ' resize does not refetch the playlist', win.loads === 1);
            page.dataset.testUri = 'spotify:playlist:2';
            win.checkCollection();
            check(type + ' clears previous artwork on a reused route', !art.isConnected && !aside.isConnected);
            if (editorial) {
                win.decoded(); await settle();
                check('Late photos cannot update a closed playlist', art.firstChild === fallback);
            }
        }
        return {passed: checks.length, checks};
    } finally { frame.remove(); }
})();
