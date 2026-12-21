const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const {test} = require('node:test');
const theme = fs.readFileSync(require.resolve('../linux/share/monet/spotify/theme.js'), 'utf8');
function section(start, end, env) {
    const source = theme.slice(theme.indexOf('    ' + start), theme.indexOf('    ' + end));
    vm.runInNewContext(source, env);
    return env;
}

test('play order keeps missing counts last and ties in release order in both directions', () => {
    const {playNumber, comparePlays} = section('const playOrders =', 'function orderPlays(', {});
    const entries = ['1,024', '—', '20\u202f020', '0', '1.024', '< 1,000']
        .map((value, index) => ({index, count: playNumber(value)}));
    const order = desc => entries.slice().sort((a,b) => comparePlays(a,b,desc)).map(entry => entry.index);
    assert.deepEqual(order(true), [2,0,4,3,1,5]);
    assert.deepEqual(order(false), [3,0,4,2,1,5]);
    assert.equal(playNumber(-1), null);
});

test('artist tabs and native release filters share one history entry per artist visit', () => {
    const stack = ['/search/sea'];
    const history = {
        get location() { return {pathname: stack.at(-1)}; },
        push(to) { stack.push(to.pathname || to); },
        replace(to) { stack[stack.length - 1] = to.pathname || to; }
    };
    section('function installArtistHistory(', 'function historyFor(', {}).installArtistHistory(history);
    history.push('/artist/abc');
    history.push('/artist/abc/discography/album');
    history.push({pathname: '/artist/abc/discography/single'});
    history.push('/artist/abc');
    history.push('/artist/abcd');
    history.push('/artist/abcd/discography/all');
    history.push('/album/123');
    assert.deepEqual(stack, ['/search/sea', '/artist/abc', '/artist/abcd/discography/all', '/album/123']);
    stack.pop(); stack.pop();
    assert.equal(history.location.pathname, '/artist/abc');
    history.push('/artist/abc/related');
    assert.equal(stack.length, 3);
});

test('scrolling reuses the viewport and heading observers without rediscovering the feed', () => {
    const callbacks = [], root = {dataset: {}}, bar = {dataset: {}};
    let scroll, scans = 0, writes = 0;
    const viewport = {scrollTop: 0};
    const main = {querySelector: () => viewport, querySelectorAll: () => { scans++; return []; }};
    const env = section('let headingObserver =', 'function syncLayout()', {
        root, find: id => id === 'topbar' ? bar : null,
        setData(node, key, value) { writes++; node.dataset[key] = String(value); },
        document: {querySelector: () => main, addEventListener(name, fn) { scroll = fn; }},
        IntersectionObserver: class {}, MutationObserver: class {observe() {}},
        requestAnimationFrame(fn) { callbacks.push(fn); return 1; }
    });
    env.syncTopbar();
    scroll({target: {scrollTop: 200}});
    assert.equal(callbacks.length, 0, 'nested carousel does not update the page');
    for (let i = 1; i < 250; i++) {
        viewport.scrollTop = i;
        scroll({target: viewport}); scroll({target: viewport});
        assert.equal(callbacks.length, 1);
        callbacks.shift()();
        assert.equal(bar.dataset.monetCompact, String(i > 48));
    }
    assert.equal(scans, 1);
    assert.equal(writes, 7); // first layout, then one threshold crossing
    viewport.scrollTop = 0;
    scroll({target: viewport}); callbacks.shift()();
    assert.equal(bar.dataset.monetCompact, 'false');
});

test('playlist covers accept Spotify mixes and mosaics and reject lookalike domains', () => {
    const {collectionImage, playlistPhoto} = section('function collectionImage(', 'async function fillCollectionDetails(', {URL});
    const mix = 'https://image-cdn-ak.spotifycdn.com/image/ab67706';
    const portrait = 'https://i.scdn.co/image/avatar';
    for (const url of [mix, portrait, 'https://mosaic.scdn.co/640/aabb', 'spotify:mosaic:AB:cd'])
        assert.equal(collectionImage(url), url);
    for (const url of ['https://i.scdn.co.example.org/a', 'https://badspotifycdn.com/a', 'file:///a', 'javascript:1', null])
        assert.equal(collectionImage(url), null);
    assert.equal(playlistPhoto({visuals: {avatarImage: {sources: [{url: portrait, width: 900, height: 900}]},
        gallery: {items: [{sources: [{url: mix, width: 960, height: 540}]}]}}}), mix);
    assert.equal(playlistPhoto({}), undefined);
});

test('wide playlists prefer a detailed landscape without changing the album choice', () => {
    const {playlistPhoto} = section('function collectionImage(', 'async function fillCollectionDetails(', {URL});
    const photo = (name, width, height) => ({url: 'https://i.scdn.co/image/' + name, width, height});
    const header = photo('header', 960, 660);
    const scene = photo('landscape', 1600, 672);
    const sources = [photo('thumbnail', 500, 240), photo('strip', 2400, 300)];
    const info = {visuals: {headerImage: {sources: [header]}, gallery: {items: [{sources}]}}};
    assert.equal(playlistPhoto(info, true), header.url);
    sources.push(scene, photo('large', 3200, 1344), photo('small', 800, 336));
    assert.equal(playlistPhoto(info, true), scene.url);
    assert.equal(playlistPhoto(info, false), header.url);
    assert.equal(playlistPhoto({visuals: {avatarImage: {sources: [header]}}}, true), header.url);
    assert.equal(playlistPhoto({}, true), undefined);
});

test('a playlist commits only the final photo and ignores a reused page before the sidebar unmounts', async () => {
    const artist = 'https://i.scdn.co/image/header', cover = 'spotify:mosaic:AB:cd';
    const info = {visuals: {headerImage: {sources: [{url: artist, width: 960, height: 540}]}}};
    const pending = [], painted = [];
    class Image {
        decode() { return new Promise((resolve, reject) => pending.push({url: this.src, resolve, reject})); }
        cloneNode() { return {src:this.src, dataset:{}}; }
    }
    const env = vm.createContext({URL, Image});
    vm.runInContext(theme.slice(theme.indexOf('    const recentArtwork ='), theme.indexOf('    const artistPhotoCrops ='))
        + theme.slice(theme.indexOf('    function collectionImage('), theme.indexOf('    async function fillCollectionDetails(')), env);
    const {revealPlaylistPhoto} = env;
    const backdrop = {isConnected: true, append(photo) { painted.push(photo.src); this.firstChild = photo; }};
    const page = {dataset: {testUri: 'spotify:playlist:a'}, querySelector: () => backdrop};
    const aside = {isConnected: true, parentElement: page, dataset: {collectionUri: page.dataset.testUri},
        querySelector: () => ({src: cover})};
    const stale = revealPlaylistPhoto(aside, info);
    assert.deepEqual(painted, []);
    assert.equal(pending[0].url, artist);
    page.dataset.testUri = 'spotify:playlist:b';
    pending.shift().resolve(); await stale;
    assert.deepEqual(painted, []);

    aside.dataset.collectionUri = page.dataset.testUri;
    const failed = revealPlaylistPhoto(aside, info);
    pending.shift().reject(); await new Promise(resolve => setImmediate(resolve));
    assert.equal(pending[0].url, cover);
    pending.shift().reject(); await failed;
    assert.deepEqual(painted, [], 'a broken cover leaves the gradient intact');
    const current = revealPlaylistPhoto(aside, info);
    pending.shift().resolve(); await current;
    await revealPlaylistPhoto(aside);
    assert.deepEqual(painted, [artist]);
});

test('photo ranking counts each credit once across all pages and stops after navigation', async () => {
    const a = {name: 'River', uri: 'spotify:artist:a'}, b = {name: 'Ocean', uri: 'spotify:artist:b'};
    const offsets = [], api = {async getContents(uri, {offset}) {
        offsets.push(offset);
        return {totalLength: 3, items: offset ? [{artists: [a]}] : [{artists: [a, b, b]}, {type: 'episode', artists: [b]}]};
    }};
    const {playlistArtists} = section('function countPlaylistArtists(', 'function renderCollectionArtists(', {nativeAPI: () => api});
    const result = await playlistArtists('playlist', () => true, 'first');
    assert.deepEqual(Array.from(result, artist => [artist.name, artist.count]), [['River', 2], ['Ocean', 1]]);
    assert.deepEqual(offsets, [0, 2]);
    assert.equal(await playlistArtists('playlist', () => true, 'first'), result);
    assert.equal(await playlistArtists('playlist', () => offsets.length < 3, 'edited'), null);
    assert.deepEqual(offsets, [0, 2, 0]);
});

test('Home waits for idle budget near the edge, with one immediate shelf at the actual end', () => {
    const timers = new Map(), observers = [], updates = [], cleanup = [];
    let id = 0;
    const window = {innerHeight: 900, MonetPerformance: {mode: 'full', interacting: true, subscribe() {}},
        setTimeout(fn) { timers.set(++id, fn); return id; }, clearTimeout(key) { timers.delete(key); },
        requestIdleCallback(fn) { timers.set(++id, fn); return id; }, cancelIdleCallback(key) { timers.delete(key); }};
    const page = {querySelector: () => ({append() {}}), closest: () => ({})};
    const document = {querySelector: () => page, addEventListener() {}, removeEventListener() {},
        createElement: () => ({addEventListener() {}, remove() {}})};
    const React = {useEffect(fn) {cleanup.push(fn());}, startTransition(fn) {fn();},
        useState(fn) {const initial = fn(); return [initial, updater => {
            if (typeof updater === 'function') updates.push(updater(initial).limit);
        }];}};
    vm.runInNewContext(fs.readFileSync(require.resolve('../linux/share/monet/spotify/home.js'), 'utf8'), {
        document, window, IntersectionObserver: class {
            constructor(fn) {observers.push(fn);} observe() {} disconnect() {}
        }});
    const step = budget => {
        const [key, fn] = timers.entries().next().value;
        timers.delete(key); fn({timeRemaining: () => budget});
    };
    const initial = window.MonetHome.useLimit(React, 40, 'Music');
    observers[0]([{isIntersecting: true}]);
    step(16); step(16);
    assert.deepEqual(updates, []);
    window.MonetPerformance.interacting = false;
    step(2); step(2); step(2);
    assert.deepEqual(updates, []);
    window.MonetPerformance.interacting = true;
    observers[1]([{isIntersecting: true}]);
    observers[1]([{isIntersecting: true}]);
    assert.deepEqual(updates, [initial + 1]);
    cleanup.at(-1)();
    assert.equal(timers.size, 0);
    window.MonetPerformance.mode = 'efficiency';
    window.MonetPerformance.interacting = false;
    window.MonetHome.useLimit(React, 40, 'Music');
    observers[2]([{isIntersecting: true}]);
    assert.equal(timers.size, 0, 'efficiency schedules no idle shelf preloading');
    observers[3]([{isIntersecting: true}]);
    assert.deepEqual(updates, [initial + 1, initial + 1], 'actual end is still reachable');
    cleanup.at(-1)();
});
