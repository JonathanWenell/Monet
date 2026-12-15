/* Run in the prepared client's DevTools context. Hold the artist request open
   to check the actual rendered loading, failure, retry and stale-response paths. */
(async () => {
    const [css, theme] = await Promise.all(['/monet.css', '/monet-theme.js'].map(url => fetch(url).then(r => r.text())));
    const frame = document.createElement('iframe');
    frame.style.cssText = 'position:fixed;left:-10000px;width:900px;height:700px';
    document.body.append(frame);
    const checks = [];
    const check = (name, value) => { if (!value) throw Error(name); checks.push(name); };
    try {
        const doc = frame.contentDocument, win = frame.contentWindow;
        doc.documentElement.dataset.monetSpotify = '1';
        const style = doc.createElement('style'); style.textContent = css; doc.head.append(style);
        doc.body.innerHTML = `<div data-testid="artist-page" data-test-uri="spotify:artist:first" data-monet-artist-view="about">
            <div data-monet-artist-content><section data-monet-artist-section="about">Native artist card</section></div></div>`;
        win.eval(`const element = (tag, cls, text) => {const n=document.createElement(tag); n.className=cls||''; n.textContent=text||''; return n};
            const setData = (n,k,v) => {n.dataset[k]=v};
            const artistDetails = new Map();
            const artistInfo = () => new Promise(resolve => {window.finishArtist = resolve});
            const appendArtistBiography = (n,text) => n.append(element('p','',text));
            ${theme.slice(theme.indexOf('    function syncArtistAbout('), theme.indexOf('    async function fillCollectionDetails('))}
            window.loadAbout = syncArtistAbout;`);
        const page = doc.querySelector('[data-testid="artist-page"]'), content = page.firstElementChild, native = content.firstElementChild;
        const begin = uri => win.loadAbout(page, content, uri);
        const settle = async info => {win.finishArtist(info); await new Promise(resolve => setTimeout(resolve, 50));};
        const visible = node => win.getComputedStyle(node).display !== 'none';
        const info = {stats: {monthlyListeners: 123456789, followers: 98765432, worldRank: 1}, profile: {name: 'First artist', biography: {text: 'Artist biography'}}};
        begin('spotify:artist:first');
        for (let i = 0; i < 10; i++) {
            await new Promise(resolve => requestAnimationFrame(resolve));
            check('pending frame ' + i + ' shows only Monet loading', !visible(native)
                && content.querySelector('[role="status"]').textContent.includes('Loading')
                && content.querySelector('.monet-artist-about').getAttribute('aria-busy') === 'true');
        }
        await settle(info);
        check('loaded biography replaces loading without the native card', !visible(native)
            && content.querySelector('h2').textContent === 'About First artist'
            && content.querySelector('.monet-artist-about').getAttribute('aria-busy') === 'false');
        const stats = content.querySelector('.monet-artist-stats');
        const cities = content.querySelector('.monet-artist-cities');
        const [listeners, followers, rank] = stats.children;
        check('ranking card identified', rank.querySelector('dt').textContent === 'World ranking');
        for (const cards of [[listeners, followers, rank], [listeners, rank], [listeners, followers], [listeners]]) {
            stats.replaceChildren(...cards);
            for (const width of [1630, 890, 641, 640, 605, 500, 300]) {
                stats.parentNode.style.width = width + 'px';
                const boxes = cards.map(card => card.getBoundingClientRect());
                const cityBox = cities.getBoundingClientRect();
                const row = stats.getBoundingClientRect();
                const label = cards.length + ' stats at ' + width;
                check(label + ' fill the row', Math.abs(boxes[0].left - row.left) < 1
                    && Math.abs(boxes.at(-1).right - row.right) < 1);
                check(label + ' aligned', boxes.every(box => Math.abs(box.height - boxes[0].height) < 1
                    && Math.abs(width > 640 ? box.top - boxes[0].top : box.left - boxes[0].left) < 1));
                if (cards.includes(rank)) {
                    const rankBox = rank.getBoundingClientRect();
                    check(label + ' ranking matches both city panel edges', Math.abs(rankBox.left - cityBox.left) < 1
                        && Math.abs(rankBox.right - cityBox.right) < 1 && rankBox.bottom < cityBox.top);
                }
                if (cards.includes(followers))
                    check(label + ' audience cards equal', Math.abs(boxes[0].width - boxes[1].width) < 1);
                check(label + ' values fit', [...stats.querySelectorAll('dd')].every(n => n.scrollWidth <= n.clientWidth + 1));
            }
        }
        content.querySelector('.monet-artist-about').remove(); begin('spotify:artist:first');
        await settle(null);
        check('failed request reveals usable native fallback', visible(native) && content.querySelector('button').textContent === 'Try again');
        content.querySelector('button').click();
        check('retry hides native fallback immediately', !visible(native) && page.dataset.monetArtistAboutState === 'loading');
        await settle(info);
        check('successful retry shows Monet biography', !visible(native) && page.dataset.monetArtistAboutState === 'ready');
        content.querySelector('.monet-artist-about').remove(); begin('spotify:artist:first');
        page.setAttribute('data-test-uri', 'spotify:artist:second');
        await settle(info);
        check('late response cannot render a previous artist biography', !content.querySelector('h2'));
    } finally { frame.remove(); }
    return {passed: checks.length, checks};
})();
