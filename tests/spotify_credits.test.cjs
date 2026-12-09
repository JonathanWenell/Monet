const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const context = vm.createContext({window: {}, AbortController});
vm.runInContext(fs.readFileSync(path.join(__dirname, '../linux/share/monet/spotify/lyrics.js'), 'utf8'), context);
const {normalizeCredits, readCredits} = context.window.MonetLyrics;
const person = (name, role, group, uri = null) => ({name, role, roleGroup: {name: group}, uri});
const response = items => ({data: {trackUnion: {__typename: 'Track', creditsTrait: {
    contributors: {items}, sources: {items: [{name: 'Atlantic Records/ATG'}]}
}}}});

test('credits retain every supplied role and group, merging only a person within that group', () => {
    const credits = normalizeCredits([
        person('Jason Mraz', 'Main Artist', 'Artist', 'spotify:artist:jason'),
        person('Jason Mraz', 'Composer', 'Composition & Lyrics', 'spotify:artist:jason'),
        person('Jason Mraz', 'Writer', 'Composition & Lyrics', 'spotify:artist:jason'),
        person('Adam Thompson', 'Assistant Engineer', 'Production & Engineering'),
        person('Chris Gehringer', 'Mastering Engineer', 'Production & Engineering'),
        person('Martin Terefe', 'Producer', 'Production & Engineering'),
        person('Tony Maserati', 'Mixing Engineer', 'Production & Engineering'),
        person('Abby Scwartz', 'Background Vocals', 'Performers'),
        person('Kristoffer Sonne', 'Drums', 'Performers'),
        person('Martin Terefe', 'Bass Guitar', 'Performers'),
        person('Martin Terefe', 'Piano', 'Performers'),
        person('Martin Terefe', 'Piano', 'Performers'),
        person('Example', 'New supplier role', 'Additional contributors'),
    ], ['Atlantic Records/ATG', 'Atlantic Records/ATG']);
    assert.equal(credits.groups.length, 5);
    assert.equal(credits.groups[1].people[0].subroles.join(' · '), 'Composer · Writer');
    assert.equal(credits.groups[2].people.length, 4);
    assert.equal(credits.groups[3].people[2].subroles.join(' · '), 'Bass Guitar · Piano');
    assert.equal(credits.sources.join(), 'Atlantic Records/ATG');
});

test('complete credits use the native query and fetch contributors beyond the first page', async () => {
    const calls = [];
    const platform = {getGraphQLLoader: () => async (query, variables) => {
        calls.push(variables);
        assert.equal(query.name, 'queryTrackCreditsModal');
        assert.equal(variables.trackUri, 'spotify:track:example');
        return response(variables.contributorsOffset === 0
            ? Array.from({length: 100}, (_, i) => person('Person ' + i, 'Violin', 'Performers'))
            : [person('Last person', 'Mastering Engineer', 'Production & Engineering')]);
    }};
    const result = await readCredits(platform, 'spotify:track:example');
    assert.equal(calls.length, 2);
    assert.equal(calls[1].contributorsOffset, 100);
    assert.equal(result.groups[0].people.length, 100);
    assert.equal(result.groups[1].people[0].name, 'Last person');
});

test('empty credits stay empty; service failures never masquerade as artist-only credits', async () => {
    const platform = value => ({getGraphQLLoader: () => async () => value});
    assert.equal((await readCredits(platform(response([])), 'spotify:track:a')).groups.length, 0);
    for (const value of [{errors: [{message: 'failed'}]}, {data: {trackUnion: {__typename: 'NotFound'}}},
        response({}), {...response([]), errors: [{message: 'partial response'}]}]) {
        await assert.rejects(readCredits(platform(value), 'spotify:track:a'));
    }
    await assert.rejects(readCredits({}, 'spotify:track:a'));
});

test('cancelled requests and repeated pages stop without presenting incomplete credits as complete', async () => {
    const abort = new AbortController();
    let calls = 0;
    await assert.rejects(readCredits({getGraphQLLoader: () => async () => {
        calls++; abort.abort(); return response([]);
    }}, 'spotify:track:a', abort.signal), {name: 'AbortError'});
    assert.equal(calls, 1);
    calls = 0;
    const repeated = response(Array.from({length: 100}, (_, i) => person('Person ' + i, 'Violin', 'Performers')));
    await assert.rejects(readCredits({getGraphQLLoader: () => async () => {
        calls++; return repeated;
    }}, 'spotify:track:a'), /remaining credits/);
    assert.equal(calls, 2);
    calls = 0;
    await assert.rejects(readCredits({getGraphQLLoader: () => async () => ++calls === 1
        ? repeated : {data: {trackUnion: {__typename: 'Track', creditsTrait: null}}}}, 'spotify:track:a'), /could not be read/);
});
