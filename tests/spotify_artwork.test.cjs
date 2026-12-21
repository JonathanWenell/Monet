const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const {test} = require('node:test');
const source = fs.readFileSync(path.join(__dirname, '../linux/share/monet/spotify/theme.js'), 'utf8');
const code = source.slice(source.indexOf('    function artistLetterboxBounds('), source.indexOf('    let artistArtwork ='));
const context = vm.createContext({}); vm.runInContext(code, context);
function photo(top = 0, bottom = 0) {
    const width = 96, height = 256, data = new Uint8ClampedArray(width * height * 4);
    for (let y = 0; y < height; y++) for (let x = 0; x < width; x++) {
        const i = (y * width + x) * 4, black = y < top || y >= height - bottom;
        data[i] = data[i + 1] = data[i + 2] = black ? 0 : 150; data[i + 3] = 255;
    }
    return {data, width, height};
}
const bounds = p => context.artistLetterboxBounds(p.data, p.width, p.height);
test('paired black letterboxing is excluded with a one-sample inset', () => {
    const crop = bounds(photo(38, 38));
    assert.equal(crop.top, 39 / 256); assert.equal(crop.bottom, 39 / 256);
});
test('normal photographs retain their framing', () => { assert.equal(bounds(photo()), null); });
test('dark scenes and a single dark edge are not treated as letterboxing', () => {
    assert.equal(bounds(photo(256, 0)), null);
    assert.equal(bounds(photo(38, 0)), null);
    assert.equal(bounds(photo(38, 16)), null);
    assert.equal(bounds(photo(2, 2)), null);
    const p = photo(38, 38);
    for (let y = 0; y < 38; y++) p.data[(y * p.width + 42) * 4] = 20;
    assert.equal(bounds(p), null, 'visible detail in dark rows must be preserved');
});
test('transparent padding never qualifies as solid black borders', () => {
    const p = photo(38, 38);
    for (let y = 0; y < 38; y++) for (let x = 0; x < p.width; x++) p.data[(y * p.width + x) * 4 + 3] = 0;
    assert.equal(bounds(p), null);
});
test('crop analysis is cached and unavailable images fall back without throwing', async () => {
    let loads = 0;
    const ctx = vm.createContext({Image: class {async decode() {loads++; throw Error('Image unavailable');}}});
    vm.runInContext(code, ctx);
    const first = ctx.artistPhotoCrop('url("https://example.test/artist.jpg")');
    assert.equal(ctx.artistPhotoCrop('url("https://example.test/artist.jpg")'), first);
    assert.equal(await first, null); assert.equal(loads, 1);
    assert.equal(await ctx.artistPhotoCrop('none'), null);
});
const galleryCode = source.slice(source.indexOf('    function artistPhotoSources('), source.indexOf('    let artistArtwork ='));
const art = (photo, width, height) => ({photo, width, height, top: 0, bottom: 0});
test('artwork colors ignore transparency and neutral borders, keep the strongest hue and lift very dark covers', () => {
    assert.equal(context.artworkAccent([255,0,0,0, 60,60,60,255, 242,242,242,255], 4), '');
    assert.equal(context.artworkAccent([219,42,45, 28,130,220, 217,42,45]), 'rgb(218, 42, 45)');
    assert.equal(context.artworkAccent([30,60,90]), 'rgb(50, 100, 150)');
});
test('page selection keeps portraits for About and distinct wider frames for releases', () => {
    const photos = [art('portrait', 600, 900), art('wide', 1600, 900), art('landscape', 1500, 1000), art('square', 800, 800), art('medium', 1200, 1000)];
    const pages = context.artistPhotoPages(photos);
    assert.equal(pages.about.photo, 'portrait'); assert.equal(pages.all.photo, 'wide');
    assert.equal(pages.album.photo, 'landscape'); assert.equal(pages.single.photo, 'medium');
    assert.equal(new Set(Object.values(pages).map(p => p.photo)).size, 5);
    assert.equal(context.artistPhotoPages([art('tiny', 160, 160)]).album, undefined);
    assert.equal(context.artistPhotoPages([photos[0]]).album.photo, 'portrait');
});
test('release art fits the upper right even before a grid or a list mounts', () => {
    for (const width of [400, 900, 2000, 3600]) {
        for (const photo of [art('square', 640, 640), art('wide', 1600, 900), art('portrait', 426, 640)]) {
            const frame = context.releaseFrame(photo, width);
            const [w, h] = frame.size.split(' ').map(parseFloat);
            assert.ok(w <= width * (width < 600 ? .86 : .5) + 1);
            assert.ok(h > 28 && h <= (width < 600 ? 245 : 350) + 1);
            assert.ok(Math.abs(frame.left + w - width) < 1);
            assert.ok(Math.abs(w / h - photo.width / photo.height) < .001);
        }
    }
});
test('small photos retain their proportions and are never enlarged beyond 25 percent', () => {
    for (const width of [400, 900, 2000, 3600]) {
        const photo = art('portrait', 426, 640), frame = context.artistPhotoFrame(photo, width, 700, false);
        const [w, h] = frame.size.split(' ').map(parseFloat), [x, y] = frame.position.split(' ').map(parseFloat);
        assert(frame.side); assert(w <= 426 * 1.25); assert(h <= 640 * 1.25);
        assert(Math.abs(w / h - 426 / 640) < .001); assert(x >= 0); assert(y === 0);
        assert(Math.abs(x + w - width) < .01);
        assert.equal(frame.left, x); assert.equal(frame.fadeHeight, h);
        assert(frame.blend > x && frame.blend < x + w);
    }
});
test('large landscape photographs fill wide pages but extreme crops use side framing', () => {
    const frame = context.artistPhotoFrame(art('wide', 2000, 1200), 1600, 1000, false);
    assert.equal(frame.side, false);
    assert.equal(context.artistPhotoFrame(art('wide', 2000, 1200), 400, 1100, false).side, true);
});
test('artist headers preserve edge-to-edge lettering at every pane size and list height', () => {
    for (const photo of [art('square', 640, 640), art('wide', 2660, 1140), art('portrait', 600, 900),
        {...art('letterboxed', 2660, 1140), top: .15, bottom: .15}]) {
        for (const width of [360, 780, 1140, 2015]) for (const height of [300, 480, 1180]) {
            const frame = context.artistPhotoFrame(photo, width, height, true);
            const [w, h] = frame.size.split(' ').map(parseFloat), [x, y] = frame.position.split(' ').map(parseFloat);
            assert(!frame.side && x >= 0 && x + w <= width + .01);
            assert(Math.abs(x * 2 + w - width) < .01, 'centered without cutting off either edge');
            assert(Math.abs(w / h - photo.width / photo.height) < .001);
            assert(Math.abs(y + h * photo.top) < .01);
            assert(Math.abs(y + h * (1 - photo.bottom) - frame.fadeHeight) < .01);
            assert(frame.fadeHeight <= height + .01);
            assert(Math.abs(w - width) < .01 || Math.abs(frame.fadeHeight - height) < .01);
        }
    }
    assert.equal(context.artistPhotoFrame(null, 600, 900, true).size, 'contain');
    const avatar = context.artistPhotoFrame(art('avatar', 640, 640), 1300, 1000, true, 360);
    assert.equal(avatar.fadeHeight, 360, 'an avatar stays above the navigation tabs');
    assert.equal(avatar.size, '360px 360px');
});
test('candidate sources use the largest supplied variant, deduplicate and reject unsafe URLs', () => {
    const ctx = vm.createContext({URL}); vm.runInContext(galleryCode, ctx);
    const info = {visuals:{gallery:{items:[{sources:[{url:'https://example.test/tiny',width:160,height:160},
        {url:'https://example.test/photo',width:640,height:640}]}, {sources:[{url:'javascript:alert(1)'}]}]},
        avatarImage:{sources:[{url:'https://example.test/photo',width:640,height:640}]}}};
    assert.deepEqual(Array.from(ctx.artistPhotoSources(info)), ['url("https://example.test/photo")']);
});
test('a banner strip matches only a detailed, sufficiently large copy of the same photo', () => {
    // The full image has 128 sampled rows. The banner contains rows 20–43.
    const picture = (name, width, height, start, span) => {
        const pixels = new Uint8ClampedArray(128 * 12 * 4);
        for (let y = 0; y < 128; y++) for (let x = 0; x < 12; x++) {
            const row = start + Math.floor((y + .5) * span / 128);
            const i = (12 * y + x) * 4;
            pixels[i] = (x * 53 + row * 37) % 256;
            pixels[i+1] = (x * 18 + row * 12) % 256;
            pixels[i+2] = (x * 71 + row * 47) % 256;
        }
        return {...art(name, width, height), colors:context.artistPhotoSample(pixels, 12, 128)};
    };
    const banner = picture('wide', 2400, 600, 20, 24);
    const complete = picture('original', 720, 960, 0, 128);
    const unrelated = picture('different', 720, 960, 0, 52);
    const tiny = picture('tiny', 240, 320, 0, 128);
    const other = [unrelated, tiny, banner, art('unreadable', 640, 960)];
    assert.equal(context.fullerArtistPhoto(banner, other), null);
    const result = context.fullerArtistPhoto(banner, [unrelated, complete]);
    assert.equal(result.image, complete);
    assert.equal(result.bottom, 44/128);
    for (const [width, height] of [[320,260], [520,300], [1916,480], [3200,480]]) {
        const frame = context.artistPortraitFrame(result, width, height);
        const [w,h] = frame.size.split(' ').map(parseFloat), [x,y] = frame.position.split(' ').map(parseFloat);
        assert.ok(x >= 0 && x + w <= width && w <= complete.width);
        assert.ok(y > 0 && y + result.bottom * h <= height * .7);
        assert.ok(Math.abs(w/h - .75) < .001);
        assert.ok(frame.fadeHeight <= height * 1.1 && frame.fadeHeight > y + result.bottom * h);
    }
    complete.colors.fill(140); banner.colors.fill(140);
    assert.equal(context.fullerArtistPhoto(banner, [complete]), null);
});
test('landscape headers extend under tracks while avatars and logos stay with the title', () => {
    const hero = 480;
    const wide = context.artistPhotoFrame(art('landscape', 2660, 1140), 1920, hero + 700, true, hero);
    assert.equal(parseFloat(wide.size), 1920);
    assert.ok(wide.fadeHeight > hero + 300 && wide.fadeHeight < hero + 400);
    for (const source of [art('logo',640,640),art('small',320,400),art('strip',2660,646),
        {...art('matte',2660,1140),top:.15,bottom:.15}]) {
        for (const width of [320, 900, 1916, 3840]) {
            const frame = context.artistPhotoFrame(source, width, hero + 700, true, hero);
            const [w,h] = frame.size.split(' ').map(parseFloat), [x,y] = frame.position.split(' ').map(parseFloat);
            assert.ok(x >= 0 && Math.abs(2*x+w-width) < .01);
            assert.ok(Math.abs(y + h*source.top)<.01);
            assert.ok(y + h*(1-source.bottom) <= hero + 700 + .01);
            if (source.width <= source.height) assert.ok(frame.fadeHeight <= hero);
            else assert.ok(Math.abs(w-width) < .01);
        }
    }
});
