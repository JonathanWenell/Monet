/* Cold navigation and responsive release layouts with only local test art. */
(async () => {
    const [theme, css] = await Promise.all(['/monet-theme.js','/monet.css'].map(p => fetch(p).then(r => r.text())));
    const frame = document.createElement('iframe');
    frame.style.cssText = 'position:fixed;left:-10000px;top:0;width:1200px;height:810px;border:0';
    document.body.append(frame);
    const checks = [];
    const check = (name, value) => {if (!value) throw Error(name); checks.push(name);};
    const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
    try {
        const win = frame.contentWindow, doc = frame.contentDocument;
        doc.documentElement.dataset.monetSpotify = '1';
        doc.head.innerHTML = '<style>' + css + '</style>';
        doc.body.style.margin = '0';
        doc.body.innerHTML = '<section data-testid="artist-page"><div><h1 data-testid="entityTitle">Heading</h1></div></section>';
        const page = doc.querySelector('section');
        win.lookups = 0;
        win.eval(`const find = (id, parent = document) => parent.querySelector('[data-testid="'+id+'"]');
            const setData = (n,k,v) => {if(n && n.dataset[k]!==String(v)) n.dataset[k]=String(v)};
            const historyFor = () => ({location:{pathname: '/artist/first/discography/album/'},replace:()=>{}});
            const selectRelease=()=>{},syncReleaseSearch=()=>{},artistChoices=new Map();
            const artistInfo = async () => ++window.lookups === 1 || window.noArt ? null :
                {visuals:{headerImage:{sources:[{url:'https://i.scdn.co/image/header', width:960,height:540}]}}};
            ${theme.slice(theme.indexOf('    function artistLetterboxBounds('),theme.indexOf('    const topQuery ='))}
            artistPhotoSources = info => info ? ['url("/monet-mist.jpg")'] : [];
            artistPhotoCrop = async () => ({width:960,height:540,top:0,bottom:0,...window.dimensions});
            window.visit = syncArtist; window.stopTest = syncArtistArtwork; window.resetGalleries = () => artistGalleries.clear();`);
        win.MonetPerformance = {mode: 'efficiency'};
        win.visit();
        check('Full efficiency opens release tabs without gallery lookup or backdrop',
            win.lookups === 0 && !page.dataset.monetArtistArtwork && page.dataset.monetArtistView === 'releases');
        win.MonetPerformance.mode = 'full';
        win.visit();
        check('A direct release visit does not depend on an Overview title or tracks', page.dataset.monetArtistView === 'releases');
        for (let i = 0; i < 30 && page.dataset.monetArtistArtwork !== '1'; i++) await wait(60);
        check('An empty first response retries on the same visit', win.lookups === 2 && page.dataset.monetArtistArtwork === '1');
        check('An unmounted release section does not limit the photo to 28 pixels',
            parseFloat(win.getComputedStyle(page,'::before').height) > 200);
        const section = doc.createElement('section');section.className = 'contentSpacing';
        const grid = doc.createElement('div'); grid.dataset.testid = 'grid-container';
        grid.style.cssText = 'display:grid;grid-template-columns:repeat(6,1fr);grid-auto-rows:1fr;gap:10px';
        grid.innerHTML = '<a href="/album/one" style="height:220px">A</a>'.repeat(20);
        section.append(grid); page.append(section);page.dataset.testUri = 'spotify:artist:first';
        const top = node => node.getBoundingClientRect().top;
        const row = i => top(grid.children[i]);
        const firstRow = () => [...grid.children].filter(card => top(card) === row(0)).length;
        const photoBottom = () => {
            const style = win.getComputedStyle(page, '::before');
            return top(page) + parseFloat(style.top) + parseFloat(style.height);
        };
        const changePhoto = async (width, height) => {
            win.stopTest(); win.resetGalleries(); win.dimensions = {width,height};
            win.visit(); await wait(60);
        };
        win.visit(); await wait(80);
        check('Three of six cards fit beside a wide photo', firstRow() === 3 && row(0) === top(grid));
        check('Subsequent rows use all columns at normal height', row(3) === row(8) && row(9) - row(3) === 230);
        grid.style.gridTemplateColumns='repeat(4,1fr)';
        frame.style.width='820px';await wait(100);
        check('The gap follows the grid when a sidebar opens', firstRow() === 2);
        check('Resizing and remounts reuse the decoded picture', win.lookups === 2);

        grid.style.gridTemplateColumns='repeat(6,1fr)';
        frame.style.width='1200px';
        await changePhoto(640,640);
        check('Four of the same six cards fit beside square art', firstRow() === 4);
        await changePhoto(400,800);
        check('Five fit beside a portrait at the same width', firstRow() === 5 && row(0) === top(grid));
        check('Only the first row grows to clear tall art', Math.abs(row(5) - Math.max(photoBottom(),row(0)+230)) < 1
            && row(11) - row(5) === 230);
        grid.dir = 'rtl'; win.visit();
        check('The photo stays on the right in right-to-left layouts', firstRow() === 5
            && grid.children[0].getBoundingClientRect().right <= page.getBoundingClientRect().right - 175);
        grid.dir = 'ltr'; win.visit();
        grid.style.paddingRight = '190px'; await wait(80);
        check('A grid that ends before the photo uses every column', firstRow() === 6 && !grid.dataset.monetReleaseSpace);
        grid.style.paddingRight = ''; await wait(80);
        const sentinel = doc.createElement('div');
        sentinel.dataset.type='sentinel'; sentinel.style.cssText='grid-column:1/-1;grid-row:span 2';
        grid.prepend(sentinel);
        check('Recycled rows retain the correct card column without another photo gap', top(sentinel) === top(grid)
            && grid.children[1].offsetLeft === grid.children[7].offsetLeft && row(1) === row(5) && row(6)-row(1) === 230);
        sentinel.remove();
        check('Scrolling back preserves the first row', firstRow() === 5);
        section.style.paddingTop='420px'; await wait(80);
        check('No space is reserved below the image', firstRow() === 6 && !grid.dataset.monetReleaseSpace);
        section.style.paddingTop='';
        frame.style.width='480px'; grid.style.gridTemplateColumns='repeat(2,1fr)'; await wait(80);
        check('A narrow grid can still fit one card beside a portrait', firstRow() === 1 && row(0) === top(grid));
        await changePhoto(960,540);
        check('If neither card fits they start together at the bottom of the photo',
            firstRow() === 2 && Math.abs(row(0) - photoBottom()) < 1 && row(2)-row(0) === 230);

        frame.style.width='1980px';
        grid.style.cssText='display:grid;grid-template-columns:repeat(auto-fill,minmax(166px,1fr));grid-auto-rows:1fr;margin:64px 40px 0';
        await changePhoto(700,800);
        check('Wide windows fit nine of eleven columns beside a small photo', firstRow() === 9 && row(9) === row(19));
        await changePhoto(1600,800);
        check('A wider picture at the same window size fits seven', firstRow() === 7 && row(7) === row(17));
        await changePhoto(2400,300);
        check('Short panoramas above the grid leave all eleven columns free', firstRow() === 11 && row(0) === top(grid));

        frame.style.width='1200px';
        grid.style.cssText='display:grid;grid-template-columns:repeat(6,1fr);grid-auto-rows:1fr;gap:10px';
        await changePhoto(960,540);
        const results = doc.createElement('section');
        results.dataset.monetReleaseView = 'grid';
        results.innerHTML = '<div class="monet-release-search-list">' + grid.innerHTML + '</div>';
        section.before(results); page.dataset.monetReleaseSearching='true'; win.visit(); await wait(80);
        const matches = results.firstChild;
        check('Filtered grids also wrap and release the hidden grid', matches.dataset.monetReleaseSpace === 'grid'
            && !grid.dataset.monetReleaseSpace && top(matches.children[0]) === top(matches)
            && top(matches.children[3]) > top(matches.children[0]));
        results.dataset.monetReleaseView='list'; win.visit();
        check('Filtered lists start immediately', !matches.dataset.monetReleaseSpace && top(matches.firstChild) === top(matches));
        results.remove(); page.dataset.monetReleaseSearching='false'; win.visit();
        check('Clearing a search restores the grid', firstRow() === 3);
        section.innerHTML='<article style="height:160px" data-monet-release="collapsed">List</article>';
        win.visit(); await wait(80);
        check('List view has no blank row or leftover grid spacing', top(section.firstChild) === top(section)
            && !section.dataset.monetReleaseSpace && !grid.dataset.monetReleaseSpace);
        win.stopTest();
        const previousLookups = win.lookups;
        win.noArt = true;
        const fresh = page.cloneNode(true);
        fresh.querySelector('section').replaceChildren(grid);
        page.replaceWith(fresh);
        win.resetGalleries();
        win.visit();
        await wait(720);
        for (let n=0; n<5; n++) { win.visit(); await wait(10); }
        check('No repeated gallery requests for an artist without photos', win.lookups === previousLookups + 2);
        check('A missing photo leaves the full grid available', firstRow() === 6 && row(0) === top(grid));
        win.stopTest();
        return {passed:checks.length,checks};
    } finally { frame.remove(); }
})();
