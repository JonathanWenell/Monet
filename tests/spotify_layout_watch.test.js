/* Exercise card discovery and deferral in an isolated real renderer. */
(async () => {
    const theme = await fetch('/monet-theme.js').then(r => r.text());
    const css = await fetch('/monet.css').then(r => r.text());
    const frame = document.createElement('iframe');
    frame.style.cssText = 'position:fixed;left:-10000px;top:0;width:900px;height:700px;border:0';
    document.body.append(frame);
    try {
        const win = frame.contentWindow, doc = frame.contentDocument;
        doc.documentElement.dataset.monetSpotify = '1';
        doc.head.innerHTML = '<style>' + css + '</style>';
        doc.body.innerHTML = '<main>' + Array.from({length: 400}, (_, i) => '<section data-testid="component-shelf" style="height:80px">Shelf '+i+'<div data-carousel-gridlist-item><div><div><button data-testid="play-button">Play</button></div></div></div></section>').join('') + '</main>';
        const scanned = [], observed = new Set(), observers = new Map();
        const originalQuery = win.Element.prototype.querySelectorAll;
        win.Element.prototype.querySelectorAll = function(selector) {
            const result = originalQuery.call(this, selector);
            if (selector === '[data-testid="component-shelf"],[data-carousel-gridlist-item]') scanned.push({body: this === doc.body, count: result.length});
            return result;
        };
        const NativeIntersectionObserver = win.IntersectionObserver;
        win.IntersectionObserver = class extends NativeIntersectionObserver {
            constructor(callback, options) { super(callback, options); this.deliver = entries => callback(entries, this); }
            observe(node) { observed.add(node); observers.set(node, this); super.observe(node); }
            unobserve(node) { observed.delete(node); super.unobserve(node); }
            disconnect() { observed.clear(); super.disconnect(); }
        };
        win.eval(`const find=(id,parent=document)=>parent.querySelector('[data-testid="'+id+'"]');
            const setData=(node,key,value)=>{if(node&&node.dataset[key]!==String(value))node.dataset[key]=String(value)};
            window.layoutPasses = 0;
            window.mounts = 0;
            const syncCollection=()=>window.mounts++;
            const artworkIntent=0, playingArtwork=null, stopSidebarMotion=()=>{}, syncAlbumPlayback=()=>{};
            const syncScrollers=()=>{},syncLayout=()=>window.layoutPasses++,leaveLibrary=()=>{};
            ${theme.slice(theme.indexOf('    function startLayout()'), theme.indexOf("    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', startLayout"))}
            startLayout();`);
        const settle = () => new Promise(resolve => setTimeout(resolve, 70));
        await settle();
        const initialObserved = observed.size;
        if (doc.querySelectorAll('[data-monet-card-play]').length !== 400) throw Error('Nested play controls lost their styling');
        if (!doc.querySelector('section[data-monet-deferred]')) throw Error('Distant shelves must defer rendering while retaining their children');
        if (doc.querySelector('[data-carousel-gridlist-item][data-monet-deferred]')) throw Error('Nested cards must not be hidden independently');
        const first = doc.querySelector('section'), visibility = observers.get(first);
        const measured = first.style.getPropertyValue('--monet-measured-height');
        const mutations = [];
        const styles = new win.MutationObserver(records => mutations.push(...records));
        styles.observe(first, {attributes: true, attributeFilter: ['style']});
        for (let i = 0; i < 4; i++) {
            visibility.deliver([{target: first, isIntersecting: true}]);
            if (first.hasAttribute('data-monet-deferred') || Math.abs(first.getBoundingClientRect().height - 80) > .1)
                throw Error('A revealed shelf must retain its natural height');
            visibility.deliver([{target: first, isIntersecting: false}]);
        }
        await settle(); styles.disconnect();
        if (mutations.length || first.style.getPropertyValue('--monet-measured-height') !== measured)
            throw Error('Scrolling must not rewrite unchanged shelf measurements');
        if (win.getComputedStyle(first.firstElementChild).getPropertyValue('--monet-measured-height').trim() !== '0px')
            throw Error('Shelf measurements must not inherit through card descendants');
        visibility.deliver([{target: first, isIntersecting: true}]);
        first.style.height = '128px'; await settle();
        visibility.deliver([{target: first, isIntersecting: false}]);
        if (Math.abs(first.getBoundingClientRect().height - 128) > .1 || first.style.getPropertyValue('--monet-measured-height') !== '128px')
            throw Error('A real shelf size change must update its retained placeholder');
        const control = doc.createElement('div'); doc.body.append(control);
        for (let i=0;i<12;i++) {
            control.innerHTML = '<div data-testid="player-controls"><button>Play</button></div>';
            await settle();
        }
        const card = doc.createElement('section'); card.dataset.testid='component-shelf';card.style.height='96px';card.textContent='Late shelf';
        const nested=doc.createElement('div');doc.body.append(nested);nested.append(card);
        await settle();
        const lateObserved=observed.has(card);
        const scansBeforeRemoval=scanned.length;
        doc.querySelector('main').remove();
        await settle();
        const remainingObserved=observed.size;
        card.remove(); await settle();
        const result={initialObserved,lateObserved,remainingObserved,finalObserved:observed.size,unchangedStyleMutations:mutations.length,
            fullPageScans:scanned.filter(s=>s.body).length,cardsVisited:scanned.reduce((sum,s)=>sum+s.count,0),scansBeforeRemoval};
        if(initialObserved!==400||!lateObserved||remainingObserved!==1||observed.size!==0)throw Error('Card observation or cleanup failed: '+JSON.stringify(result));
        // Home keeps real geometry while offscreen. Simulate the native rich
        // grid's intrinsic estimate, late content and a narrow-window reflow.
        const home = doc.createElement('section'); home.dataset.testid = 'home-page';
        home.style.cssText = 'width:600px;display:flex;flex-direction:column;height:180px';
        const shelf = doc.createElement('section'); shelf.dataset.testid = 'component-shelf';
        shelf.style.cssText = 'contain-intrinsic-height:auto 260px;display:flex;flex-direction:column;flex:1 1 auto;min-height:0';
        const grid = doc.createElement('div'); grid.dataset.testid = 'grid-container';
        grid.style.cssText = 'display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:8px';
        for (let i = 0; i < 4; i++) {
            const cell = doc.createElement('div'); cell.style.height = '90px';
            cell.innerHTML = '<button>Open recommendation</button>'; grid.append(cell);
        }
        shelf.append(grid); home.append(shelf); doc.body.append(home); await settle();
        const homeVisibility = observers.get(shelf);
        const beforeFeed = win.layoutPasses;
        const nextShelf = shelf.cloneNode(true);
        home.append(nextShelf); await settle();
        if (!observed.has(nextShelf) || win.layoutPasses !== beforeFeed)
            throw Error('New Home shelves should only need local setup');
        nextShelf.remove(); await settle();
        if (observed.has(nextShelf) || win.layoutPasses !== beforeFeed)
            throw Error('Cleaning up Home shelves must not rescan the application');
        homeVisibility.deliver([{target: shelf, isIntersecting: false}]);
        if (shelf.style.getPropertyValue('--monet-measured-height'))
            throw Error('Home does not use placeholders and must not write measured styles');
        const height = shelf.getBoundingClientRect().height;
        if (grid.getBoundingClientRect().bottom > shelf.getBoundingClientRect().bottom + .1)
            throw Error('A Home shelf must not shrink below its native grid content');
        if (win.getComputedStyle(shelf).contentVisibility !== 'visible'
                || win.getComputedStyle(shelf).visibility !== 'hidden'
                || win.getComputedStyle(shelf).containIntrinsicHeight !== 'none')
            throw Error('Offscreen Home must retain layout and suppress only painting');
        shelf.style.setProperty('--monet-measured-height', '999px');
        if (Math.abs(shelf.getBoundingClientRect().height - height) > .1)
            throw Error('A stale Home placeholder must not change its geometry');
        const late = doc.createElement('div'); late.style.height = '145px'; grid.append(late);
        await settle(); const expanded = shelf.getBoundingClientRect().height;
        if (expanded <= height) throw Error('Offscreen Home must reflect newly loaded content');
        home.style.width = '190px'; await settle(); const narrow = shelf.getBoundingClientRect().height;
        if (narrow <= expanded) throw Error('Offscreen Home must reflow at the new window width');
        if (grid.getBoundingClientRect().bottom > shelf.getBoundingClientRect().bottom + .1)
            throw Error('All grid rows must remain inside the shelf after resizing');
        homeVisibility.deliver([{target: shelf, isIntersecting: true}]);
        if (win.getComputedStyle(shelf).visibility !== 'visible'
                || win.getComputedStyle(shelf).containIntrinsicHeight !== 'none'
                || Math.abs(shelf.getBoundingClientRect().height - narrow) > .1)
            throw Error('Revealing Home must not change intrinsic sizing or move its content');
        const focused = grid.querySelector('button'); focused.focus({preventScroll: true});
        homeVisibility.deliver([{target: shelf, isIntersecting: false}]);
        if (doc.activeElement !== focused || shelf.hasAttribute('data-monet-deferred'))
            throw Error('A shelf containing keyboard focus must stay visible');
        // Home combines all tall recommendations into one native grid. A
        // changing footer must not re-size a row or hide its gallery controls.
        const rich = doc.createElement('div');
        rich.innerHTML = `<div><div style="display:flex;flex-direction:column;gap:8px;container-type:inline-size">
            <header style="height:20px">Recommended</header>
            <div data-encore-id="box" style="position:relative;width:100%;aspect-ratio:.769;display:flex;flex-direction:column">
                <div><div data-testid="carousel-scroller" style="will-change:transform;overflow:auto;white-space:nowrap">
                    <div data-carousel-item style="width:800px;height:40px"><img style="scale:1.1"></div>
                </div><button data-testid="carousel-next-button">Next</button></div>
                <footer style="height:80px;will-change:height;transition:height .4s"><button>Play</button></footer>
            </div></div></div>`;
        grid.append(rich); await settle();
        const box = rich.querySelector('[data-encore-id=box]'), footer = box.querySelector('footer');
        const gallery = box.querySelector('[data-testid=carousel-scroller]');
        // A late cover must wait for scrolling to stop and for idle
        // time. Repeated load events should not queue the same cover twice.
        const idle = [], delays = [];
        const timer = win.setTimeout;
        win.setTimeout = (fn, delay) => delay === 250 ? delays.push(fn) : timer.call(win, fn, delay);
        win.requestIdleCallback = fn => idle.push(fn);
        win.MonetPerformance = {interacting: true, mode: 'full'};
        const connection = {effectiveType: '4g', saveData: false};
        Object.defineProperty(win.navigator, 'connection', {value: connection, configurable: true});
        const thumbnail = doc.createElement('img');
        thumbnail.dataset.testid = 'card-image';
        thumbnail.loading = 'lazy';
        Object.defineProperty(thumbnail, 'complete', {value: false});
        box.prepend(thumbnail);
        const image = gallery.querySelector('img');
        Object.defineProperty(image, 'naturalWidth', {value: 500});
        let currentSrc = 'cover-one';
        Object.defineProperty(image, 'currentSrc', {get: () => currentSrc});
        let decodes = 0;
        image.decode = async () => { ++decodes; };
        const extra = image.parentElement.cloneNode(true);
        gallery.firstElementChild.after(extra);
        const background = extra.querySelector('img');
        Object.defineProperty(background, 'naturalWidth', {value: 500});
        background.decode = async () => { throw Error('Background gallery panel decoded early'); };
        background.dispatchEvent(new win.Event('load'));
        if (idle.length || background.decoding !== 'async')
            throw Error('Late panels must use async decoding without taking the next front cover’s slot');
        extra.remove();
        for (let i = 0; i < 2; ++i) image.dispatchEvent(new win.Event('load'));
        if (idle.length !== 1) throw Error('A single idle job should handle the gallery');
        idle.shift()({timeRemaining: () => 10});
        if (decodes || delays.length !== 1 || thumbnail.loading !== 'lazy')
            throw Error('No cover work during input');
        win.MonetPerformance.interacting = false;
        delays.shift()();
        idle.shift()({timeRemaining: () => 10});
        await Promise.resolve();
        if (decodes !== 1) throw Error('An already downloaded cover should warm once');
        if (thumbnail.loading !== 'eager' || thumbnail.decoding !== 'async' || thumbnail.fetchPriority !== 'low')
            throw Error('An idle gallery should prepare its small thumbnail at low priority');
        idle.shift()({timeRemaining: () => 10});
        image.dispatchEvent(new win.Event('load'));
        if (idle.length) throw Error('A repeated load after finishing should not restart the decoder');
        currentSrc = 'cover-two';
        image.dispatchEvent(new win.Event('load'));
        idle.shift()({timeRemaining: () => 10});
        await Promise.resolve();
        if (decodes !== 2) throw Error('A reused image must allow its replacement artwork to warm');
        idle.shift()({timeRemaining: () => 10});
        for (const [mode, saveData, effectiveType] of [['reduced', false, '4g'], ['full', true, '4g'], ['full', false, '3g']]) {
            win.MonetPerformance.mode = mode;
            Object.assign(connection, {saveData, effectiveType});
            thumbnail.loading = 'lazy';
            currentSrc += '-next';
            image.dispatchEvent(new win.Event('load'));
            idle.shift()({timeRemaining: () => 10});
            await Promise.resolve();
            idle.shift()({timeRemaining: () => 10});
            if (thumbnail.loading !== 'lazy') throw Error('Respect the connection and rendering budget');
        }
        thumbnail.remove();
        const before = decodes;
        currentSrc = 'queued';
        image.dispatchEvent(new win.Event('load'));
        win.MonetPerformance.mode = 'efficiency';
        idle.shift()({timeRemaining: () => 10});
        currentSrc = 'efficiency';
        image.dispatchEvent(new win.Event('load'));
        await Promise.resolve();
        if (decodes !== before || idle.length || delays.length) throw Error('Efficiency must discard queued photos and skip fresh covers');
        win.MonetPerformance.mode = 'full';
        // A whole grid may arrive before the first idle callback. Check
        // the queue limit, detached cards and one front photo per idle turn.
        connection.effectiveType = '4g';
        const batch = [];
        for (let i = 0; i < 21; i++) {
            const cell = rich.cloneNode(true), front = cell.querySelector('[data-carousel-item] img');
            Object.defineProperties(front, {
                naturalWidth: {value: 500}, currentSrc: {value: 'album-' + i}
            });
            front.decode = async () => { batch.push(i); };
            grid.append(cell);
            front.dispatchEvent(new win.Event('load'));
            if (i === 0) cell.remove();
        }
        for (let turn = 0; turn < 20; turn++) {
            if (idle.length !== 1) throw Error('A burst of covers must share one idle callback');
            idle.shift()({timeRemaining: () => 10});
            await Promise.resolve();
            if (batch.length !== turn) throw Error('Detached covers must be skipped and each idle turn bounded');
        }
        idle.shift()({timeRemaining: () => 10});
        if (idle.length || batch.at(-1) !== 19) throw Error('The idle queue must stop at twenty');
        while (rich.nextElementSibling) rich.nextElementSibling.remove();
        win.setTimeout = timer;
        result.idleDecodes = decodes;
        const beforeHover = shelf.getBoundingClientRect().height;
        if (win.getComputedStyle(box).contain !== 'strict' || win.getComputedStyle(footer).transitionDuration !== '0s'
                || win.getComputedStyle(gallery).willChange !== 'auto' || win.getComputedStyle(gallery.querySelector('img')).scale !== 'none')
            throw Error('Tall recommendations must isolate layout and suppress background motion');
        if (win.getComputedStyle(grid.firstElementChild).contain === 'strict')
            throw Error('Ordinary cards must keep intrinsic sizing');
        footer.style.height = '136px';
        const next = rich.querySelector('[data-testid=carousel-next-button]');
        next.focus({preventScroll:true}); gallery.scrollLeft = 64;
        if (Math.abs(shelf.getBoundingClientRect().height - beforeHover) > .1
                || doc.activeElement !== next || gallery.scrollLeft < 63)
            throw Error('Footer expansion must preserve the grid, focus and horizontal scrolling');
        for (const width of [400, 900]) {
            home.style.width = width + 'px';
            const bounds = box.getBoundingClientRect();
            if (!bounds.height || Math.abs(bounds.width / bounds.height - .769) > .005
                    || bounds.bottom > shelf.getBoundingClientRect().bottom + .1)
                throw Error('Tall cards must preserve native artwork geometry on resize');
        }
        result.recommendationGrid = true;
        shelf.remove();
        home.style.cssText = 'width:600px;display:flex;flex-flow:row wrap';
        const carousel = doc.createElement('section'); carousel.dataset.testid = 'component-shelf';
        carousel.style.cssText = 'width:900px;min-width:100%;flex:0 1 auto';
        carousel.innerHTML = `<div><div data-testid="carousel-scroller">Wide carousel</div>
            <img data-testid="card-image" style="will-change:opacity">
            <button data-testid="play-button" style="will-change:transform">Play</button>
            <button data-testid="carousel-next-button" style="animation-name:arrow">Next</button></div>`;
        home.append(carousel); await settle();
        for (const item of carousel.querySelectorAll('img,[data-testid=play-button]'))
            if (win.getComputedStyle(item).willChange !== 'auto') throw Error('Idle Home items retained permanent layers');
        const arrow = carousel.querySelector('[data-testid=carousel-next-button]');
        if (win.getComputedStyle(arrow).animationName !== 'none') throw Error('Inactive carousel kept its edge animation');
        arrow.focus({preventScroll:true});
        if (doc.activeElement !== arrow || win.getComputedStyle(arrow).animationName !== 'arrow')
            throw Error('Keyboard focus must restore native carousel behavior');
        if (observed.has(carousel) || carousel.hasAttribute('data-monet-deferred'))
            throw Error('A compact Home carousel must scroll without toggling inherited visibility');
        if (carousel.getBoundingClientRect().width > home.getBoundingClientRect().width + .1)
            throw Error('A Home carousel must still shrink to the available viewport width');
        home.remove(); await settle();
        if (observed.size) throw Error('Leaving Home must release its shelf observers');
        result.homeGeometryAndFocus = true;
        if (win.mounts) throw Error('Home cards must not run collection layout');
        const collection = doc.createElement('section');
        collection.dataset.testid = 'playlist-page';
        await new Promise(resolve => win.requestAnimationFrame(() => { doc.body.append(collection); resolve(); }));
        if (win.mounts !== 1) throw Error('A new collection must be sized before the next animation frame');
        collection.innerHTML = '<header><h1 data-testid="entityTitle">Playlist</h1></header>';
        await Promise.resolve();
        if (win.mounts !== 2) throw Error('A late header must be sized in the same commit');
        collection.insertAdjacentHTML('beforeend', '<div data-testid="tracklist-row">Song</div>');
        await Promise.resolve();
        if (win.mounts !== 2) throw Error('Track rows must not remeasure a header');
        result.collectionMount = true;
        const show = hidden => {
            Object.defineProperty(doc, 'hidden', {configurable: true, value: hidden});
            doc.dispatchEvent(new win.Event('visibilitychange'));
        };
        show(true);
        const passes = win.layoutPasses, queries = scanned.length;
        const lateShelf = doc.createElement('section');
        lateShelf.dataset.testid = 'component-shelf';
        doc.body.append(lateShelf);
        await settle();
        if (win.layoutPasses !== passes || observed.size || queries !== scanned.length)
            throw Error('A minimized page must release the gallery observers and ignore updates');
        show(false);
        await settle();
        if (!observed.has(lateShelf) || win.layoutPasses !== passes + 1)
            throw Error('Restoring must pick up the latest shelves in one pass');
        result.minimizeRestore = true;
        return result;
    } finally { frame.remove(); }
})();
