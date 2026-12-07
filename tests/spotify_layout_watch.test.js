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
        };
        win.eval(`const find=(id,parent=document)=>parent.querySelector('[data-testid="'+id+'"]');
            const setData=(node,key,value)=>{if(node&&node.dataset[key]!==String(value))node.dataset[key]=String(value)};
            const syncScrollers=()=>{},syncLayout=()=>{},leaveLibrary=()=>{};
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
        homeVisibility.deliver([{target: shelf, isIntersecting: false}]);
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
        shelf.remove();
        home.style.cssText = 'width:600px;display:flex;flex-flow:row wrap';
        const carousel = doc.createElement('section'); carousel.dataset.testid = 'component-shelf';
        carousel.style.cssText = 'width:900px;min-width:100%;flex:0 1 auto';
        carousel.innerHTML = '<div><div data-testid="carousel-scroller">Wide carousel</div></div>';
        home.append(carousel); await settle();
        if (carousel.getBoundingClientRect().width > home.getBoundingClientRect().width + .1)
            throw Error('A Home carousel must still shrink to the available viewport width');
        home.remove(); await settle();
        if (observed.size) throw Error('Leaving Home must release its shelf observers');
        result.homeGeometryAndFocus = true;
        return result;
    } finally { frame.remove(); }
})();
