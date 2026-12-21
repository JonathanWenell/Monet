const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const {test} = require('node:test');
const theme = fs.readFileSync(require.resolve('../linux/share/monet/spotify/theme.js'), 'utf8');
const between = (start, end) => theme.slice(theme.indexOf('    ' + start), theme.indexOf('    ' + end));
function fixture() {
    const calls = [], images = [], timers = new Map(), events = {};
    let id = 0, now = 100;
    const context = vm.createContext({
        Date: {now: () => now}, URL, nativePlatform:{}, navigator:{connection:{}},
        window:{innerWidth:1280,MonetPerformance:{}}, root:{dataset:{}},
        document:{addEventListener(key, fn) { events[key] = fn; }},
        setTimeout(fn) { timers.set(++id, fn); return id; }, clearTimeout(key) { timers.delete(key); },
        nativeAPI: () => context.api,
        api: {async getContents(uri, options) {
            calls.push([uri,options.offset]);
            return {totalLength:1,items:[{artists:[{uri:'spotify:artist:a',name:'A'}]}]};
        }},
        artistInfo: async () => ({visuals:{headerImage:{sources:[{url:'https://i.scdn.co/image/a',width:960,height:540}]}}}),
        artistPhotoCrop(photo, keep) { images.push([photo,keep]); },
        Image: class {
            constructor() { this.naturalWidth=960; this.naturalHeight=540; }
            async decode() { images.push([this.src,this.fetchPriority]); }
        }
    });
    vm.runInContext(between('const recentArtwork =','const artistPhotoCrops =')
        + between('function artistPhotoSources(', 'function artistPhotoPages(')
        + between('function collectionImage(', 'async function fillCollectionDetails(')
        + between('function countPlaylistArtists(', 'function renderCollectionArtists(')
        + between('let artworkIntent,','// The native play/pause button'),context);
    function intent(path, type='pointerover') {
        const link = {isConnected:true, href:path, matches:() => true, querySelector:() => null,
            closest:() => link, contains:() => false, getAttribute:() => link.href};
        events[type]({type,target:link});
        return link;
    }
    const run = async () => {
        const work = [...timers.values()];
        timers.clear();
        for (const fn of work) await fn();
    };
    return {context,calls,images,intent,run,advance:ms=>now+=ms};
}
test('recent artwork evicts by decoded pixels and recency, ignoring oversized images', () => {
    const {context:{rememberPicture:put,cachedPicture:get}} = fixture();
    const art = (src, size) => ({src,naturalWidth:size,naturalHeight:size});
    put(art('a',2048)); put(art('b',2048)); assert.ok(get('a'));
    put(art('c',1600)); assert.ok(!get('b') && get('a') && get('c'));
    put(art('oversized',4000)); assert.ok(!get('oversized') && get('c'));
    for (let i=0;i<13;i++) put(art(String(i),32));
    assert.ok(!get('0') && get('1') && get('12'));
});
test('Full efficiency drops a queued hover and skips new pointer and keyboard preloads', async () => {
    const {context, calls, images, intent, run} = fixture();
    intent('/playlist/a');
    context.root.dataset.monetPerformance = 'efficiency';
    await run();
    intent('/artist/a', 'focusin'); await run();
    intent('/playlist/b'); await run();
    assert.deepEqual(calls, []);
    assert.deepEqual(images, []);
});
test('only the final hover is prepared and opening it uses the cached ranking and photo', async () => {
    const {context:c,calls,images,intent,run,advance} = fixture();
    intent('/playlist/a'); intent('/playlist/b?si=example'); await run();
    assert.deepEqual(calls,[['spotify:playlist:b',0]]);
    assert.deepEqual(images,[['https://i.scdn.co/image/a','low']]);
    assert.ok(c.cachedPicture(images[0][0]));
    assert.equal((await c.playlistArtists('spotify:playlist:b',()=>true,'key',1))[0].count,1);
    assert.equal(calls.length,1);
    advance(60001);
    await c.playlistArtists('spotify:playlist:b',()=>true,'key',1);
    assert.equal(calls.length,2);
});
test('intent stops on recycled links, disconnection, input pressure or constrained connections', async () => {
    const {context:c,images,calls,intent,run} = fixture();
    intent('/playlist/a').href='/playlist/b'; await run();
    intent('/playlist/c').isConnected=false; await run();
    for (const [object,key,value] of [[c.root.dataset,'monetPerformance','reduced'], [c.window.MonetPerformance,'interacting',true],
        [c.document,'hidden',true],[c.navigator.connection,'effectiveType','3g'],[c.navigator.connection,'saveData',true]]) {
        intent('/playlist/a'); object[key]=value; await run(); delete object[key];
    }
    assert.deepEqual([calls,images],[[],[]]);
    intent('/artist/a','focusin'); await run();
    assert.deepEqual(images,[['url("https://i.scdn.co/image/a")',true]]);
});
test('a preview never ranks partial tracks or follows pagination, real visits still do', async () => {
    const {context:c,images,intent,run} = fixture();
    const offsets = [];
    c.api.getContents = async (uri,{offset}) => {
        offsets.push(offset);
        return {totalLength:2,items:[{artists:[{uri:'spotify:artist:a',name:'A'}]}]};
    };
    intent('/playlist/a'); await run(); intent('/playlist/a'); await run();
    assert.deepEqual(offsets,[0]); assert.deepEqual(images,[]);
    const credits = await c.playlistArtists('spotify:playlist:a',()=>true,'key',2);
    assert.equal(credits[0].count,2); assert.deepEqual(offsets,[0,0,1]);
});
test('clicking while a preview is pending shares the first read, an edited playlist gets a fresh read', async () => {
    const {context:c} = fixture();
    const requests=[];
    c.api.getContents = () => new Promise(resolve=>requests.push(resolve));
    const peek = c.playlistArtists('x',()=>true,null);
    const open = c.playlistArtists('x',()=>true,'first',0);
    assert.equal(requests.length,1);
    requests.shift()({totalLength:0,items:[]}); await Promise.all([peek,open]);
    const old = c.playlistArtists('x',()=>true,'second',1);
    const edited = c.playlistArtists('x',()=>true,'third',2);
    assert.equal(requests.length,2);
    for (const finish of requests) finish({totalLength:0,items:[]});
    await Promise.all([old,edited]);
});
