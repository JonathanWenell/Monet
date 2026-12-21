/* Click real DOM headers and measure the resulting visual order without playing audio. */
(async () => {
    const [theme, css] = await Promise.all(['/monet-theme.js','/monet.css'].map(p => fetch(p).then(r => r.text())));
    const frame = document.createElement('iframe');
    frame.style.cssText = 'position:fixed;left:-10000px;top:0;width:1050px;height:800px;border:0';
    document.body.append(frame);
    const checks = [];
    const check = (name, value) => {if (!value) throw Error(name); checks.push(name);};
    try {
        const win = frame.contentWindow, doc = frame.contentDocument;
        doc.documentElement.dataset.monetSpotify = '1';
        doc.head.innerHTML = '<style>' + css + '[role="row"]{height:48px;display:flex}[role="gridcell"]{width:120px}</style>';
        win.eval(`const propsFor = (node,key) => node[key],nativeAPI = () => ({play:(context,view,options)=>window.played=options.skipTo.index});
            ${theme.slice(theme.indexOf('    const element ='),theme.indexOf('    async function playPersonal('))}
            ${theme.slice(theme.indexOf('    const playOrders ='),theme.indexOf('    let headingObserver ='))}`);
        doc.body.innerHTML = '<div data-testid="album-page"><div data-testid="track-list" role="grid" aria-rowcount="6">'
            + '<div data-monet-track-heading role="presentation"><div role="row">'
            + ['#','Title','Plays','Time'].map((name,i)=>'<div role="columnheader" aria-colindex="'+(i+1)+'"><span>'+name+'</span></div>').join('')
            + '</div></div><div role="presentation">' + ['2,001','—','10 880','0','2,001'].map((value,i) =>
                '<div role="row" data-num="'+(i+1)+'"><div data-testid="tracklist-row"><button role="gridcell">'+(i+1)+'</button>'
                + '<div role="gridcell">Title</div><div role="gridcell" aria-colindex="3">'+value+'</div></div></div>').join('') + '</div></div></div>';
        const grid = doc.querySelector('[role="grid"]'), body = grid.lastChild;
        const [number,title,plays,time] = grid.querySelectorAll('[role="columnheader"] span');
        const visual = () => [...body.children].sort((a,b)=>a.getBoundingClientRect().top-b.getBoundingClientRect().top)
            .map(row=>row.dataset.num).join('');
        const html = grid.firstChild.innerHTML;
        let played = false;
        body.children[2].querySelector('button').onclick = () => {played=true};
        plays.click();
        check('High to low keeps ties stable, zero real and unknown counts last', visual()==='31542');
        body.children[2].querySelector('button').click();
        check('Row controls stay attached to their own track',played);
        time.click();
        check('Time has no effect',visual()==='31542');
        plays.click();
        check('Second click sorts low to high',visual()==='41532');
        title.click();
        check('Title restores release order', visual()==='12345');
        plays.click();number.click();
        check('Number restores release order',visual()==='12345');
        check('Headers have no new sort icons or text',grid.firstChild.innerHTML===html);
        plays.textContent='Spelningar';
        plays.click();
        check('Swedish Plays heading works',visual()==='31542');
        body.firstChild.remove();
        await Promise.resolve();
        check('Unmounted rows release their sort state',!grid.hasAttribute('data-monet-play-order'));
        grid.album = {uri:'spotify:album:one',nrTracks:8,items:Array.from({length:8},(_,index) =>
            ({uri:'spotify:track:'+index,name:'Name '+index,playcount:index*7,trackNumber:index+1,durationMs:60000}))};
        plays.click();
        const items=grid.querySelectorAll('.monet-ordered-track');
        check('A virtual list projects all album tracks',items.length===8 && items[0].textContent.includes('Name 7'));
        items[0].querySelector('button').click();
        check('Playback uses the original album index',win.played===7);
        number.click();
        check('Reset restores the original virtual list',!grid.querySelector('.monet-play-order') && body.offsetHeight>0);
        const all = grid.album.items;
        grid.album.items = all.slice(0, 2);
        const reads = [];
        grid.fetchTracks = async offset => {
            reads.push(offset);
            return {items:all.slice(offset,offset+4)};
        };
        plays.click();
        await new Promise(resolve=>setTimeout(resolve,30));
        check('A long album loads the full ordering before display',reads.join(',')==='0,4'
            && grid.querySelectorAll('.monet-ordered-track').length===8);
        title.click();
        let finish;
        grid.fetchTracks=()=>new Promise(resolve=>{finish=resolve;});
        plays.click();number.click();finish({items:all});
        await new Promise(resolve=>setTimeout(resolve,30));
        check('Restoring album order cancels delayed rows',!grid.querySelector('.monet-play-order'));
        grid.firstChild.removeAttribute('data-monet-track-heading');
        grid.tracks=all;
        number.textContent='Title';title.textContent='Album';
        plays.click();
        title.click();
        check('An unmarked heading is still available and Album does not reset a compact list',
            grid.firstChild.offsetHeight>0 && grid.querySelectorAll('.monet-ordered-track').length===8);
        number.click();
        check('Title resets a compact list without a number column',!grid.querySelector('.monet-play-order'));
        return {passed:checks.length,checks};
    } finally { frame.remove(); }
})();
