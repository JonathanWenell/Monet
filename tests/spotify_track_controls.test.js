/* Exercise both playlist pickers and album navigation without a Spotify account. */
(async () => {
    const [theme, css] = await Promise.all(['/monet-theme.js','/monet.css'].map(p => fetch(p).then(r => r.text())));
    const frame = document.createElement('iframe');
    frame.style.cssText = 'position:fixed;top:0;left:-6000px;width:990px;height:720px;border:0';
    document.body.append(frame);
    const checks = [];
    const check = (name, value) => { if (!value) throw Error(name); checks.push(name); };
    const wait = (ms = 60) => new Promise(resolve => setTimeout(resolve, ms));
    try {
        const win = frame.contentWindow, doc = frame.contentDocument;
        const el = selector => doc.querySelector(selector);
        doc.documentElement.dataset.monetSpotify = '1';
        doc.head.innerHTML = '<style>' + css + '</style>';
        doc.body.innerHTML = '<main data-testid="artist-page" data-test-uri="spotify:artist:a"><section class="monet-personal"></section></main>'
            + '<div popover="manual" class="monet-lyrics-popup" style="top:32px;left:40px;height:580px;width:690px">Lyrics</div>';
        const popup = el('[popover]');
        popup.showPopover();
        const pos = popup.getBoundingClientRect();
        const sheet = doc.createElement('div'); sheet.id = 'curation-sheet-list';
        sheet.style.cssText = 'position:fixed;inset:20px'; doc.body.append(sheet);
        check('Native picker is reachable above the open popover', doc.elementFromPoint(90,100) === sheet
            && win.getComputedStyle(popup).visibility === 'hidden');
        sheet.remove();
        check('Closing native picker restores popup in place',popup.matches(':popover-open')
            && win.getComputedStyle(popup).visibility === 'visible' && pos.left === popup.getBoundingClientRect().left);
        const saved = [], read = [];
        const playlists = ['Liked Songs','Driving','Evening'].map((name,i) => ({name,uri:'spotify:playlist:p'+i,hasCuratedItems:!i}));
        let fail = false, finish;
        win.curation = {
            async getCurationContexts(args) {
                read.push(args);
                if (args.textFilter==='late') await new Promise(resolve => {finish=resolve;});
                const all = playlists.filter(p=>p.name.toLowerCase().includes(args.textFilter));
                return {items:all.slice(args.offset,args.offset+2),totalLength:all.length};
            },
            async curateItems(...args) {
                if (fail) throw Error('offline');
                saved.push(args);return true;
            }
        };
        let update, state = {item:{uri:'spotify:track:b'}, context:{uri:'spotify:playlist:other'},isPaused:false};
        win.player={getState:()=>state,getEvents:()=>({addListener:(type,fn)=>{update=fn;return ()=>{update=null;};}})};
        win.MonetPersonalCache={playCount:()=>1200000};
        win.eval(`const find=id=>document.querySelector('[data-testid="'+id+'"]');
            const personal={offset:2,total:2},personalCache=null,personalArtwork=()=>null,repairPersonalArtwork=()=>{};
            const personalFor=()=>['a','b'].map(id=>({uri:'spotify:track:'+id,name:'Track '+id,duration:{totalMilliseconds:130000}}));
            const nativeAPI=name=>name==='CurationAPI'?window.curation:window.player;
            const setData=(node,key,value)=>{node.dataset[key]=value;},propsFor=(node,key)=>node[key];
            ${theme.slice(theme.indexOf('    const element ='),theme.indexOf('    async function playPersonal('))}
            ${theme.slice(theme.indexOf('    function openTrackPicker('),theme.indexOf('    function syncPersonal('))}
            ${theme.slice(theme.indexOf('    let albumPlayback;'),theme.indexOf('    const playOrders ='))}
            renderPersonal(); window.watchAlbum=syncAlbumPlayback;`);
        const button=doc.querySelectorAll('.monet-personal-add')[1];
        check('Each personal track has a separate, named Add action',button.getAttribute('aria-label')==='Add Track b to playlist');
        button.click(); await wait();
        check('Picker asks for writable lists for this track',read[0].curatedItemUri==='spotify:track:b' && read[0].flatten);
        check('Popover yields to personal picker',el('dialog').open && win.getComputedStyle(popup).visibility==='hidden');
        check('Existing membership is checked and protected',el('label input').checked && el('label input').disabled);
        el('.monet-picker-list button').click();await wait();
        check('More appends rather than replacing earlier results',doc.querySelectorAll('label').length===3 && read.at(-1).offset===2);
        doc.querySelectorAll('label input')[2].click();
        const query = value => {
            const input=el('input[type="search"]');
            input.value=value;input.dispatchEvent(new win.Event('input'));
        };
        query('late');await wait(230);query('driving');await wait(230);finish();await wait();
        check('Late responses cannot replace newer search results',el('.monet-picker-list').textContent==='Driving');
        el('label input').click();el('.monet-picker-add').click();await wait();
        check('Only selected additions reach Spotify',JSON.stringify(saved)===JSON.stringify([['spotify:track:b',
            ['spotify:playlist:p2','spotify:playlist:p1'],[]]]));
        check('Successful save restores lyrics and marks the button',!el('dialog') && button.dataset.added==='true'
            && popup.matches(':popover-open') && win.getComputedStyle(popup).visibility==='visible');
        fail=true; button.click(); await wait(); doc.querySelectorAll('label input')[1].click();el('.monet-picker-add').click();await wait();
        check('Failure keeps the dialog usable and clears unconfirmed choices',el('dialog')?.open &&
            el('.monet-picker-add').disabled && el('.monet-picker-status').textContent.includes('Could not confirm'));
        el('.monet-picker-actions button').click();await wait();
        check('Cancel leaves the library alone',saved.length===1 && !el('dialog'));
        frame.style.width='340px';await wait();
        check('Add fits a compact artist page',button.getBoundingClientRect().right<=340 &&
            el('.monet-personal').scrollWidth<=el('.monet-personal').clientWidth);
        popup.hidePopover();
        doc.body.innerHTML='<main data-testid="album-page" data-test-uri="spotify:album:one"><div data-testid="track-list">'
            + '<div data-testid="tracklist-row"><a href="/track/a">Same title</a></div>'
            + '<div data-testid="tracklist-row"><button>Play</button>Same title</div></div></main>';
        const album=el('main'), [a,b]=doc.querySelectorAll('[data-testid="tracklist-row"]');
        b.uri='spotify:track:b';
        let played=0;el('button').onclick=()=>played++;
        win.watchAlbum(album);await wait();
        check('Playlist playback marks the correct album recording on entry',b.dataset.monetPlaying==='playing' &&
            !a.dataset.monetPlaying && b.getAttribute('aria-current')==='true' && win.getComputedStyle(b).boxShadow!=='none');
        el('button').click();check('Album Play retains its own handler',played===1);
        state.item.uri='spotify:track:a';update();await wait();
        check('Changing tracks clears the previous marker',a.dataset.monetPlaying==='playing' &&
            !b.hasAttribute('aria-current') && !b.hasAttribute('data-monet-playing'));
        state.isPaused=true;update();await wait();
        check('Pause is reflected',a.dataset.monetPlaying==='paused');
        a.querySelector('a').href='/track/new';await wait();
        check('Recycled rows lose the marker',!a.dataset.monetPlaying);
        const sorted=doc.createElement('div');sorted.className='monet-ordered-track';sorted.dataset.monetTrackUri=state.item.uri;
        b.parentElement.append(sorted);await wait();
        check('Late and sorted rows get the current marker',sorted.dataset.monetPlaying==='paused');
        state.context.uri='spotify:album:one';state.item.uri=b.uri;state.isPaused=false;update();await wait();
        check('Direct playback leaves Spotify’s native marker alone',!el('[data-monet-playing]'));
        win.watchAlbum(null);check('Going back releases the subscription',!update);
        return {passed:checks.length,checks};
    } finally {frame.remove();}
})();
