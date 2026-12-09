const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync(require('node:path').join(__dirname, '../linux/share/monet/spotify/theme.js'), 'utf8');
const code = source.slice(source.indexOf('    function attachFreshShuffle()'), source.indexOf('    let videoVolumeAttached'));
test('native playlist shuffle gets fresh sessions; explicit track and other actions stay exact', () => {
    let action, cleanup, serial = 0;
    const events = {addListener: (name, fn) => action=fn, removeListener: (name, fn) => {assert.equal(fn,action);action=null;}};
    const ctx = vm.createContext({nativeAPI:name=>name === 'PlayerAPI' ? {getEvents:()=>events} : null, crypto:{randomUUID:()=>`random-${++serial}`},window:{addEventListener:(name,fn)=>cleanup=fn}});
    vm.runInContext(code+';attachFreshShuffle()',ctx);
    const play = options => ({data:{action:'play',context:{uri:'spotify:playlist:abc123'},options}});
    const first=play({shuffle:true}), next=play({shuffle:true});action(first);action(next);
    assert.notEqual(first.data.options.sessionId,next.data.options.sessionId);
    for (const e of [play({shuffle:false}), play({shuffle:true,skipTo:{trackIndex:0}}),
        {data:{action:'resume',options:{shuffle:true}}},
        {data:{action:'play',context:{uri:'spotify:album:abc123'},options:{shuffle:true}}}]) {
        action(e);assert.equal(e.data.options.sessionId,undefined);
    }
    cleanup();assert.equal(action,null);
});

function setup(initial, saved = new Map()) {
    let action, remembered, cleanup, serial = 0;
    const events = {addListener: (_, fn) => action = fn, removeListener: () => action = null};
    const shuffleEvents = {addListener: (_, fn) => remembered = fn, removeListener: () => remembered = null};
    const player = {getEvents: () => events, getState: () => ({shuffle: initial})};
    const store = {getItem: key => saved.get(key), setItem: (key, value) => saved.set(key, value)};
    const ctx = vm.createContext({
        nativeAPI: name => ({PlayerAPI: player, LocalStorageAPI: store,
            ShuffleAPI: {getEvents: () => shuffleEvents}})[name],
        crypto: {randomUUID: () => 'session-' + ++serial},
        window: {addEventListener: (_, fn) => cleanup = fn}
    });
    vm.runInContext(code + ';attachFreshShuffle()', ctx);
    return {
        state(value) { initial = value; },
        play(uri, options = {}) { action({data: {action: 'play', context: {uri}, options}}); return options; },
        choose(mode, contextURI = 'spotify:playlist:first') { remembered({data: {shuffleMode: mode, contextURI}}); },
        cleanup() { cleanup(); assert.equal(action, null); assert.equal(remembered, null); }
    };
}
test('shuffle follows the latest user choice across playlists, artists, albums and restarts', () => {
    const saved = new Map(), fixture = setup(false, saved);
    fixture.choose(1);
    for (const uri of ['spotify:playlist:next', 'spotify:artist:next', 'spotify:album:next',
        'spotify:collection:tracks', 'spotify:list:popular-release-segments-main-roles:artist_next']) {
        assert.equal(fixture.play(uri, {shuffle: false}).shuffle, true, uri);
    }
    fixture.cleanup();
    const restarted = setup(false, saved);
    assert.equal(restarted.play('spotify:playlist:new', {shuffle: false}).shuffle, true);
    restarted.choose(0, 'spotify:artist:next');
    assert.equal(restarted.play('spotify:playlist:old', {shuffle: true}).shuffle, false);
    restarted.cleanup();
    assert.equal(setup(true, saved).play('spotify:album:new', {shuffle: true}).shuffle, false);
});
test('first-run playback state can arrive after the theme attaches', () => {
    const saved = new Map(), fixture = setup(undefined, saved);
    fixture.state(true);
    assert.equal(fixture.play('spotify:playlist:first', {shuffle: false}).shuffle, true);
    fixture.cleanup();
    assert.equal(setup(false, saved).play('spotify:artist:next', {shuffle: false}).shuffle, true);
});
test('explicit tracks stay selected, podcasts stay untouched, and Smart Shuffle retains its native mode', () => {
    const fixture = setup(true);
    const skipTo = {index: 4, uid: 'chosen'};
    const selected = fixture.play('spotify:playlist:a', {shuffle: false, skipTo});
    assert.equal(selected.shuffle, true);
    assert.equal(selected.skipTo, skipTo);
    assert.equal(selected.sessionId, undefined);
    for (const uri of ['spotify:show:abc', 'spotify:episode:abc', 'spotify:track:abc']) {
        const options = {shuffle: false};
        assert.deepEqual(fixture.play(uri, options), {shuffle: false});
    }
    const modes = {context_enhancement: 'RECOMMENDATION', other: 'keep'};
    fixture.choose(2);
    assert.equal(fixture.play('spotify:playlist:a', {shuffle: true, modes}).modes, modes);
    fixture.choose(0);
    const disabled = fixture.play('spotify:playlist:a', {shuffle: true, modes});
    assert.equal(disabled.shuffle, false);
    assert.deepEqual({...disabled.modes}, {context_enhancement: 'NONE', other: 'keep'});
    fixture.cleanup();
});
