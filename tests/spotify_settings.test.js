/* Exercise native select elements, including custom presets and search filtering. */
(async () => {
    const css = await fetch('/monet.css').then(r=>r.text());
    const frame = document.createElement('iframe');
    frame.style.cssText = 'position:fixed;top:0;left:-6000px;width:920px;height:740px;border:0';
    document.body.append(frame);
    const checks = [];
    const check = (name, value) => { if (!value) throw Error(name); checks.push(name); };
    const wait = () => new Promise(resolve=>setTimeout(resolve,75));
    // Computed color-mix() values serialize as color(srgb ...), not rgb(...).
    const canvas = document.createElement('canvas').getContext('2d',{willReadFrequently:true});
    const pixel = color => {
        canvas.clearRect(0,0,1,1);
        canvas.fillStyle=color;
        canvas.fillRect(0,0,1,1);
        return [...canvas.getImageData(0,0,1,1).data];
    };
    const luminance = color => pixel(color).slice(0,3).map(v=>v/255).reduce((sum,v,i)=>
        sum + [.2126,.7152,.0722][i] * (v<=.04045 ? v/12.92 : ((v+.055)/1.055)**2.4),0);
    const contrast = style => {
        const a=luminance(style.color),b=luminance(style.backgroundColor);
        return (Math.max(a,b)+.05)/(Math.min(a,b)+.05);
    };
    try {
        const win=frame.contentWindow,doc=frame.contentDocument,root=doc.documentElement;
        root.dataset.monetSpotify='1';
        doc.head.innerHTML='<style>body{margin:0} [data-testid="settings-page"]{display:flex;flex-direction:column}'
            + '.group,.setting{display:grid}.setting{grid-template-columns:2fr 1fr}.group.filtered{display:none}'
            + 'select{width:100%;color:#fff;background:#fff}.eq{display:flex}.settings-right{display:flex;justify-content:flex-end}'
            + '</style><style>'+css+'</style>';
        doc.body.innerHTML='<div data-testid="settings-page"><div><h1>Settings</h1></div>'
            + '<div class="group"><h2>Playback</h2><div class="setting"><div><label for="volume">Volume level</label></div>'
            + '<div class="settings-right"><span><select id="volume"><option>Normal</option><option>Quiet</option></select></span></div></div>'
            + '<div class="setting"><div style="grid-column:1/-1"><div class="eq"><label for="desktop.equalizer.preset">Presets</label>'
            + '<span><select id="desktop.equalizer.preset"><option>Flat</option><option>Bass booster</option><option>Classical</option>'
            + '<optgroup label="Custom presets"><option>Morning</option></optgroup></select></span><button>Save preset</button></div></div></div></div>'
            + '<div class="group filtered"><h2>Hidden search result</h2></div></div>';
        const page=doc.body.firstChild, select=doc.getElementById('desktop.equalizer.preset');
        for (const light of ['mist','smoke']) {
            root.dataset.monetLight=light;
            await wait();
            const style=node=>win.getComputedStyle(node);
            check(light+' pairs every dropdown, option and custom preset with an opaque background',
                [...page.querySelectorAll('select,option,optgroup')].every(node=>{
                    const s=style(node);
                    return pixel(s.backgroundColor)[3]===255 && contrast(s)>=4.5;
                }));
            check(light+' declares matching native palette',style(select).colorScheme===(light==='mist'?'light':'dark'));
            check(light+' leaves filtered sections hidden',!doc.querySelector('.filtered').offsetHeight);
            check(light+' uses Monet section typography',style(doc.querySelector('h2')).fontFamily.includes('Monet Fraunces'));
        }
        let preset;
        select.onchange=()=>{preset=select.value;};
        select.selectedIndex=1;select.dispatchEvent(new win.Event('change'));
        check('Spotify still receives preset changes',preset==='Bass booster');
        for (const width of [840,520,340]) {
            frame.style.width=width+'px';await wait();
            check(width+'px no horizontal overflow',page.scrollWidth<=page.clientWidth && select.getBoundingClientRect().right<=width);
            check(width+'px label and control do not overlap',
                doc.querySelector('.eq label').getBoundingClientRect().right<=select.getBoundingClientRect().left ||
                doc.querySelector('.eq label').getBoundingClientRect().bottom<=select.getBoundingClientRect().top);
        }
        return {passed:checks.length,checks};
    } finally {frame.remove();}
})();
