#!/usr/bin/env node
// Generates a vendor-branded, single-file copy of xmodel-builder.html that only offers that vendor's fixtures.
// Usage: node build-vendor.js --vendor "Mattos Designs" --match mattos --url https://www.mattosdesigns.com [--out file.html]
const fs = require('fs');
const path = require('path');

const args = {};
for (let i = 2; i < process.argv.length; i += 2) args[process.argv[i].replace(/^--/, '')] = process.argv[i + 1];
if (!args.vendor || !args.match) {
  console.error('Usage: node build-vendor.js --vendor "Name" --match <regex, case-insensitive> [--url https://...] [--out file.html]');
  process.exit(1);
}

const root = __dirname;
const light = args.theme === 'light';
const linkColor = light ? '#c16452' : (args.gold || '#fbbf24');
const re = new RegExp(args.match, 'i');
const slug = args.vendor.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
const out = args.out || path.join(root, 'vendor', 'xmodel-builder-' + slug + '.html');

let html = fs.readFileSync(path.join(root, 'xmodel-builder.html'), 'utf8');
const catalog = JSON.parse(fs.readFileSync(path.join(root, 'moving_heads_channel_types.json'), 'utf8'));
const presets = catalog.moving_heads.filter(p => re.test(p.name));
if (!presets.length) { console.error('No presets match /' + args.match + '/i'); process.exit(1); }

function replaceOnce(label, from, to) {
  const idx = html.indexOf(from);
  if (idx < 0) { console.error('Build failed: could not find "' + label + '" in xmodel-builder.html (template changed?)'); process.exit(1); }
  html = html.slice(0, idx) + (typeof to === 'function' ? to() : to) + html.slice(idx + from.length);
}
function replaceRegex(label, rx, to) {
  if (!rx.test(html)) { console.error('Build failed: could not find "' + label + '" in xmodel-builder.html (template changed?)'); process.exit(1); }
  html = html.replace(rx, to);
}

const vendor = args.vendor;
const vendorLink = args.url ? '<a href="' + args.url + '" target="_blank" rel="noopener" style="color:' + linkColor + ';">' + vendor + '</a>' : vendor;

// 1. Baked-in preset list -> vendor fixtures only
replaceRegex('BUILTIN_PRESETS array', /let BUILTIN_PRESETS = \[[\s\S]*?\n\];/, () => 'let BUILTIN_PRESETS = ' + JSON.stringify(presets, null, 2) + ';\nconst VENDOR_MATCH = new RegExp(' + JSON.stringify(args.match) + ', "i");');

// 2. Live catalog refresh keeps working but is filtered to the vendor
replaceOnce('remote preset assignment', 'BUILTIN_PRESETS = data.moving_heads;', 'BUILTIN_PRESETS = data.moving_heads.filter(p => VENDOR_MATCH.test(p.name));\n    if (BUILTIN_PRESETS.length === 0) throw new Error("No vendor presets in catalog");');
replaceOnce('default preset', /const DEFAULT_PRESET_NAME = '[^']*';/.exec(html) ? /const DEFAULT_PRESET_NAME = '[^']*';/.exec(html)[0] : '', 'const DEFAULT_PRESET_NAME = ' + JSON.stringify(presets[0].name) + ';');
replaceOnce('remote status message', "'Loaded ' + BUILTIN_PRESETS.length + ' moving heads from the repository.'", "'Loaded ' + BUILTIN_PRESETS.length + ' " + vendor.replace(/'/g, "\\'") + " moving heads.'");
replaceOnce('remote fallback message', "'Using built-in preset list (remote catalog unreachable).'", "'Using built-in preset list.'");

// 3. Branding
replaceOnce('title', '<title>xLights Moving Head .xmodel Builder</title>', '<title>' + vendor + ' xLights .xmodel Builder</title>');
replaceOnce('h1', '<h1>xLights Moving Head .xmodel Builder</h1>', '<h1>' + vendor + ' &mdash; xLights Moving Head .xmodel Builder</h1>');
replaceOnce('subtitle', '<p>Generate a DMX moving-head .xmodel for any quantity of heads (up to 8).</p>', '<p>Generate a DMX moving-head .xmodel for your ' + vendor + ' fixtures, for any quantity of heads (up to 8).</p>');
if (args.url) {
  replaceOnce('about link', '<a class="about-link" href="https://github.com/AGFazio/Moving-Heads#readme" target="_blank" rel="noopener" aria-label="About this tool">About</a>',
    '<a class="about-link" href="' + args.url + '" target="_blank" rel="noopener" aria-label="' + vendor + ' website">' + vendor + '</a>');
}

// 3b. Vendor theme: purple (primary), blue (secondary), gold (highlight). Override with --purple --blue --gold --scale.
const purple = args.purple || '#8b5cf6';
const blue = args.blue || '#3b82f6';
const gold = args.gold || '#fbbf24';
const rgbOf = c => c.replace('#', '').match(/../g).map(h => parseInt(h, 16)).join(',');
const pr = rgbOf(purple), bl = rgbOf(blue), go = rgbOf(gold);
const darkTheme = `
  /* vendor theme */
  body { background: #0b0b1a; color: #e6e8f5; zoom: ${args.scale || 1.2}; }
  header { background: linear-gradient(180deg, #1b1245 0%, #0f1536 55%, #0b0b1a 100%); border-bottom: 3px solid ${gold}; box-shadow: 0 6px 24px rgba(${pr},0.25); padding: 38px 28px 30px; }
  header::before { width: 100%; height: 4px; background: linear-gradient(90deg, ${purple}, ${blue}, ${gold}); top: 0; }
  header::after { width: 90px; height: 3px; background: linear-gradient(90deg, ${purple}, ${blue}, ${gold}); box-shadow: 0 0 12px rgba(${go},0.5); }
  header h1 { font-size: 32px; font-weight: 900; text-transform: uppercase; letter-spacing: 0.04em; background: linear-gradient(180deg, #ffffff 0%, ${gold} 100%); -webkit-background-clip: text; background-clip: text; text-shadow: none; }
  header p { color: #b4b9dc; }
  .about-link { color: ${gold}; border-color: rgba(${go},0.6); background: rgba(${go},0.08); font-weight: 600; }
  .about-link:hover { color: #0b0b1a; background: ${gold}; border-color: ${gold}; }
  fieldset { background: #14142b; border: 1px solid #2a2d5a; border-left: 4px solid ${blue}; border-radius: 6px; box-shadow: 0 4px 14px rgba(0,0,0,0.45); }
  legend { background: linear-gradient(90deg, ${purple}, ${blue}); color: #ffffff; border: none; border-radius: 4px; letter-spacing: 0.1em; font-weight: 800; }
  label, .help, .field-tip, .chlist-header, .rgbw-cell label { color: #b4b9dc; }
  input[type="text"], input[type="number"], textarea, select { background: #0d0d20; border-color: #33376b; color: #f1f2fb; }
  input[type="text"]:focus, input[type="number"]:focus, textarea:focus, select:focus { border-color: ${blue}; box-shadow: 0 0 0 3px rgba(${bl},0.3); }
  button { background: linear-gradient(180deg, ${purple} 0%, #6d3fe0 100%); color: #ffffff; border: 1px solid ${gold}; border-radius: 4px; text-transform: uppercase; letter-spacing: 0.05em; font-weight: 800; box-shadow: 0 3px 10px rgba(${pr},0.4); }
  button:hover { filter: brightness(1.15); box-shadow: 0 4px 14px rgba(${go},0.35); }
  button.secondary { background: #20244a; color: #e6e8f5; border: 1px solid #33376b; box-shadow: none; }
  .preset-select { border-color: rgba(${go},0.65); }
  .head-radio { background: #0d0d20; border-color: #33376b; color: #e6e8f5; border-radius: 4px; }
  .head-radio:hover { background: #1b1f45; }
  .head-radio:has(input:checked) { border-color: ${gold}; background: rgba(${pr},0.25); }
  input[type="radio"], input[type="checkbox"] { accent-color: ${args.green || '#22c55e'}; }
  summary, .pane-title, .help-btn { color: ${gold}; }
  .feat-body h4 { color: ${gold}; }
  .feat { border-top-color: #2a2d5a; }
  .feat-summary, .feat-head, .feat-num, .feat-body h4 span, .feat-body h5 span, .feat-unit span { color: #b4b9dc; }
  pre.preview { background: #0d0d20; border-color: #2a2d5a; }
  .modal-box { background: #14142b; border: 1px solid #2a2d5a; border-top: 4px solid ${gold}; border-radius: 6px; }
  .modal-box h3 { color: ${gold}; text-transform: uppercase; letter-spacing: 0.04em; }
  .modal-box p, .info-modal .modal-box .modal-body, .info-modal .modal-box .modal-body p { color: #d6d9ef; }
  #orientIcon .head-body { fill: ${purple}; }
  #orientIcon .beam { stroke: ${gold}; }
  #orientIcon .ring { fill: #20244a; stroke: #33376b; }
`;
const lightTheme = `
  /* vendor theme: light */
  body { background: #fbfbfb; color: #5c5c5c; font-family: Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; zoom: ${args.scale || 1.15}; }
  header { background: #ffffff; border-bottom: 1px solid #dfe3e8; box-shadow: none; padding: 30px 28px 34px; }
  header::before, header::after { display: none; }
  .vendor-logo { display: block; max-width: 230px; height: auto; margin: 0 auto 22px; }
  header h1 { font-size: 30px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.02em; background: none; -webkit-background-clip: border-box; background-clip: border-box; -webkit-text-fill-color: #171717; color: #171717; text-shadow: none; padding-bottom: 14px; position: relative; }
  header h1::after { content: ""; position: absolute; left: 50%; bottom: 0; transform: translateX(-50%); width: 56px; height: 3px; background: #e02424; border-radius: 2px; }
  header p { color: #5c5c5c; font-style: normal; font-size: 15px; }
  header p.version-disclaimer, p.version-disclaimer-modal { color: #7a4b00; background: #fff6e0; border-color: #f0d28a; }
  header p.version-disclaimer code, p.version-disclaimer-modal code { background: rgba(0,0,0,0.07); color: #232323; }
  .about-link { color: #171717; background: #ffffff; border-color: #c9ced6; font-weight: 600; }
  .about-link:hover { color: #ffffff; background: #232323; border-color: #232323; }
  fieldset { background: #ffffff; border: 1px solid #dfe3e8; border-radius: 4px; box-shadow: 0 1px 3px rgba(0,0,0,0.06); }
  legend { background: #0b1a3a; color: #ffffff; border: none; border-radius: 3px; letter-spacing: 0.1em; font-weight: 600; padding: 4px 12px; }
  label, .help, .field-tip, .chlist-header, .rgbw-cell label { color: #5c5c5c; }
  label[for="presetSelect"], .orient-radios label, label[for="tiltUpsideDown"] { color: #171717 !important; }
  p.help[style*="f9e2af"] { color: #7a4b00 !important; }
  .orient-rec { color: #15803d !important; }
  input[type="text"], input[type="number"], textarea, select { background: #ffffff; border-color: #c9ced6; color: #171717; }
  input[type="text"]:focus, input[type="number"]:focus, textarea:focus, select:focus { border-color: #c16452; box-shadow: 0 0 0 3px rgba(193,100,82,0.2); }
  button { background: #232323; color: #ffffff; border: 1px solid #232323; border-radius: 3px; text-transform: uppercase; letter-spacing: 0.06em; font-weight: 600; box-shadow: none; }
  button:hover { background: #c16452; border-color: #c16452; filter: none; box-shadow: none; }
  button.secondary { background: #ffffff; color: #232323; border-color: #232323; }
  .help-btn { background: #e9ecf0; color: #232323; border: none; }
  .help-btn:hover { background: #dfe3e8; }
  .preset-select { border-color: #232323; }
  .head-radio { background: #ffffff; border-color: #c9ced6; color: #171717; border-radius: 3px; }
  .head-radio:hover { background: #f2f2f2; }
  .head-radio:has(input:checked) { border-color: #232323; background: #f2f2f2; }
  input[type="radio"], input[type="checkbox"] { accent-color: ${args.green || '#22c55e'}; }
  summary, .pane-title { color: #171717; }
  .feat-body h4, .feat-body h5, .feat-check { color: #171717; }
  .feat { border-top-color: #e3e3e3; }
  .feat-summary, .feat-head, .feat-num, .feat-body h4 span, .feat-body h5 span, .feat-unit span { color: #5c5c5c; }
  pre.preview { background: #f2f2f2; border-color: #dfe3e8; color: #232323; }
  .status { color: #15803d; }
  .modal-box { background: #ffffff; border: 1px solid #dfe3e8; border-top: 4px solid #e02424; border-radius: 4px; }
  .modal-box h3 { color: #171717; text-transform: uppercase; letter-spacing: 0.03em; font-weight: 600; }
  .modal-box p, .info-modal .modal-box .modal-body, .info-modal .modal-box .modal-body p { color: #5c5c5c; }
  .modal-box .modal-actions.confirm-actions button.secondary { background: #ffffff; color: #232323; border: 1px solid #232323; }
  #orientIcon .ring { fill: #f2f2f2; stroke: #c9ced6; }
  #orientIcon text { fill: #8a8f98; }
  #orientIcon .head-body { fill: #0b1a3a; }
  #orientIcon .beam { stroke: #e02424; }
`;
const theme = light ? lightTheme : darkTheme;
if (light) replaceOnce('inter font', '<style>', '<link rel="preconnect" href="https://fonts.googleapis.com"><link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">\n<style>');
replaceOnce('theme injection point', '</style>', theme + '</style>');

// 4. Preset-only: hide the "Add new Moving Head" option and catalog wording
replaceOnce('fixture-mode radios', '<div style="display:flex; gap:24px; margin-bottom:12px; align-items:flex-start;">', '<div style="display:none;">');
replaceOnce('presets help text', 'Built-in presets are pre-configured Moving Heads kept in a shared catalog. The list grows as new Moving Heads are added.', 'Pre-configured settings for ' + vendor + ' Moving Heads.');
replaceOnce('preset label', 'Load a preset Moving Head &darr;', 'Choose your ' + vendor + ' Moving Head &darr;');

// 5. Welcome dialog
replaceOnce('welcome title', 'Welcome to the xLights Moving Head .xmodel Builder', 'Welcome to the ' + vendor + ' xLights .xmodel Builder');
replaceOnce('welcome intro', 'for any DMX moving-head fixture.</p>', 'for ' + vendor + ' moving-head fixtures.</p>');
replaceRegex('welcome fixture step', /<li>Pick your fixture from the <b>Choose preset<\/b>[^\n]*<\/li>/, '<li>Pick your fixture from the <b>Choose your ' + vendor + ' Moving Head</b> dropdown.</li>');
replaceRegex('welcome footer', /<p>For full details, the channel-type reference[^\n]*<\/p>/, '<p>Questions about your fixtures? Visit ' + vendorLink + '.</p>');

// 6. Numbered steps (only sections visible in preset mode) + instructions link
const steps = ['Fixture', 'Model', 'String Groups', 'Pan motor parameters', 'Tilt motor parameters', 'Output'];
steps.forEach((name, i) => replaceOnce('legend ' + name, '<legend>' + name + '</legend>', '<legend>Step ' + (i + 1) + ' &middot; ' + name + '</legend>'));

const instrFile = 'instructions-' + slug + '.html';
replaceOnce('header open', '  <h1>', '  <a class="about-link" style="right:auto; left:20px;" href="' + instrFile + '" target="_blank" rel="noopener">Instructions</a>\n' + (light && args.logo ? '  <img class="vendor-logo" src="' + args.logo + '" alt="' + vendor + '">\n' : '') + '  <h1>');
replaceRegex('welcome quick start', /<p><b>Quick start:<\/b><\/p>\s*<ol>[\s\S]*?<\/ol>/,
  '<p><b>Quick start:</b></p>\n      <ol>\n' +
  '        <li><b>Step 1:</b> Choose your ' + vendor + ' Moving Head.</li>\n' +
  '        <li><b>Step 2:</b> Set the <b>Quantity of heads</b>.</li>\n' +
  '        <li><b>Step 3:</b> Leave the String Groups as they are (or tick any extras you want).</li>\n' +
  '        <li><b>Step 4:</b> Confirm the <b>Head orientation at rest</b>.</li>\n' +
  '        <li><b>Step 5:</b> Tick <b>Upside Down</b> if the heads are hung upside down.</li>\n' +
  '        <li><b>Step 6:</b> Click <b>Generate and Download xmodel</b>.</li>\n' +
  '        <li>In xLights, <b>delete any existing moving head models and groups</b>, then use the <b>Import</b> icon in Layout to import your <code>.xmodel</code>.</li>\n' +
  '      </ol>\n      <p>Need more detail? Open the <a href="' + instrFile + '" target="_blank" rel="noopener" style="color:' + linkColor + ';">Instructions</a> page.</p>');

let instr = `<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>${vendor} .xmodel Builder Instructions</title>
<style>
  * { box-sizing: border-box; }
  body { margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #0b0b1a; color: #e6e8f5; line-height: 1.65; zoom: ${args.scale || 1.2}; }
  header { background: linear-gradient(180deg, #1b1245 0%, #0f1536 55%, #0b0b1a 100%); border-bottom: 3px solid ${gold}; padding: 34px 20px 26px; text-align: center; position: relative; }
  header::before { content: ""; position: absolute; top: 0; left: 0; right: 0; height: 4px; background: linear-gradient(90deg, ${purple}, ${blue}, ${gold}); }
  h1 { margin: 0; font-size: 30px; font-weight: 900; text-transform: uppercase; letter-spacing: 0.04em; background: linear-gradient(180deg, #fff 0%, ${gold} 100%); -webkit-background-clip: text; background-clip: text; -webkit-text-fill-color: transparent; }
  header p { margin: 8px 0 0; color: #b4b9dc; font-style: italic; }
  .btn { display: inline-block; margin-top: 20px; padding: 16px 40px; font-size: 18px !important; border-radius: 6px !important; box-shadow: 0 4px 16px rgba(${pr},0.5); background: linear-gradient(180deg, ${purple} 0%, #6d3fe0 100%); color: #fff; border: 1px solid ${gold}; border-radius: 4px; text-decoration: none; font-weight: 800; text-transform: uppercase; letter-spacing: 0.05em; font-size: 13px; }
  main { max-width: 820px; margin: 0 auto; padding: 26px 20px 50px; }
  .card { background: #14142b; border: 1px solid #2a2d5a; border-left: 4px solid ${blue}; border-radius: 6px; padding: 18px 22px; margin: 0 0 18px; box-shadow: 0 4px 14px rgba(0,0,0,0.45); }
  .tag { display: inline-block; background: linear-gradient(90deg, ${purple}, ${blue}); color: #fff; font-size: 12px; font-weight: 800; letter-spacing: 0.1em; text-transform: uppercase; padding: 3px 12px; border-radius: 4px; margin-bottom: 10px; }
  h2 { margin: 0 0 8px; font-size: 18px; color: ${gold}; }
  p { margin: 0 0 10px; color: #d6d9ef; }
  ul, ol { margin: 0 0 10px 20px; padding: 0; color: #d6d9ef; }
  li { margin-bottom: 5px; }
  code { background: rgba(0,0,0,0.35); padding: 1px 6px; border-radius: 3px; font-size: 0.92em; color: #f5e7ff; }
  .warn { border-left-color: ${gold}; background: rgba(${go},0.07); }
  a { color: ${gold}; }
</style>
</head>
<body>
<header>
  <h1>${vendor} Builder Instructions</h1>
  <p>Create xLights moving head models for your ${vendor} fixtures in six steps.</p>
  <a class="btn" href="xmodel-builder-${slug}.html">Open the Builder</a>
</header>
<main>

  <div class="card warn">
    <span class="tag">Before you start</span>
    <h2>Delete your existing moving head models</h2>
    <p><b>In xLights, delete all existing moving head models and groups before importing new ones.</b> Leftovers will conflict with the new import and break the way the heads work. This includes:</p>
    <ul>
      <li>Models named <code>MH1</code>, <code>MH2</code>, &hellip;</li>
      <li>The <code>MH Dimmer</code>, <code>MH Pan</code>, <code>MH Shutter</code> and <code>MH Tilt</code> string groups (and any other <code>MH</code> string groups)</li>
      <li><code>Group - MH ALL</code></li>
    </ul>
    <p>You also need <b>xLights 2026.09 or newer</b>. Earlier versions can't import multi-model <code>.xmodel</code> files. The gobo, prism, focus, frost and strobe settings need <b>2026.23 or newer</b>.</p>
  </div>

  <div class="card">
    <span class="tag">Step 1</span>
    <h2>Fixture</h2>
    <p>Choose your ${vendor} moving head from the dropdown. Its channel layout, motor settings and colors load automatically. There is nothing else to enter.</p>
  </div>

  <div class="card">
    <span class="tag">Step 2</span>
    <h2>Model</h2>
    <p>Pick the <b>Quantity of heads</b>, from 1 to 8. This is how many heads will be added to your layout. The limit of 8 comes from the xLights <i>Advanced Moving Head</i> effect, which supports at most 8 fixtures at a time.</p>
  </div>

  <div class="card">
    <span class="tag">Step 3</span>
    <h2>String Groups</h2>
    <p>A String Group is one row that sets the same channel on every head by hand.</p>
    <ul>
      <li>Leave <b>Dimmer, Shutter, Pan and Tilt</b> checked. They are the ones most people use.</li>
      <li>Most people can leave the others (such as Color, Gobo or Zoom) unticked. Only functions your fixture has are listed.</li>
    </ul>
  </div>

  <div class="card">
    <span class="tag">Step 4</span>
    <h2>Pan motor parameters</h2>
    <ul>
      <li><b>Pan Direction</b> is already set for your fixture. If you want to double-check it, click the <b>?</b> button for the test.</li>
      <li><b>Head orientation at rest</b>: choose which way the head points when powered on, as seen from in front of the stage (Right, Left, Front or Back). The picture rotates to match your choice.</li>
      <li>Options marked <span style="color:#22c55e;">(Recommended Position)</span> suit your fixture's pan direction. Grayed-out options aren't recommended.</li>
    </ul>
  </div>

  <div class="card">
    <span class="tag">Step 5</span>
    <h2>Tilt motor parameters</h2>
    <p>Tick <b>Mount &rarr; Upside Down</b> if your fixtures are hung upside down (for example from a truss or roof). Leave it unticked for heads sitting on the ground.</p>
  </div>

  <div class="card">
    <span class="tag">Optional</span>
    <h2>Beam settings</h2>
    <p>You can skip this. Your heads will work without it. These settings tell xLights what your gobo, prism, zoom and strobe values do, so the preview and the Moving Head effect can use them. If the page says <b>Included for this head</b>, there is nothing to do. Otherwise, click <b>Set up</b> and enter them from your manual.</p>
  </div>

  <div class="card">
    <span class="tag">Step 6</span>
    <h2>Output</h2>
    <p>Click <b>Generate and Download xmodel</b>. A file named like <code>4 heads MH.xmodel</code> is saved to your Downloads folder.</p>
  </div>

  <div class="card">
    <span class="tag">Then, in xLights</span>
    <h2>Import your heads</h2>
    <ol>
      <li>Make sure the old moving head models and groups are deleted (see the top of this page).</li>
      <li>Open the <b>Layout</b> tab and click the <b>Import</b> icon.</li>
      <li>Drag a box on the layout where you want the heads, then choose your <code>.xmodel</code> file from your Downloads folder.</li>
    </ol>
  </div>

</main>
</body>
</html>
`;
// Instructions page: section ids + jump links + footer (+ light theme and logo)
const jumpItems = [];
instr = instr.replace(/<div class="card( warn)?">(\s*)<span class="tag">([^<]+)<\/span>/g, (m, warn, ws, tag) => {
  const id = tag.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
  jumpItems.push('<a href="#' + id + '">' + tag + '</a>');
  return '<div class="card' + (warn || '') + '" id="' + id + '">' + ws + '<span class="tag">' + tag + '</span>';
});
const navHtml = '<nav class="jump">' + jumpItems.join('') + '</nav>';
const footerHtml = '<footer>' + (args.url ? 'Questions about your fixtures? Visit <a href="' + args.url + '" target="_blank" rel="noopener">' + vendor + '</a>.' : vendor) + '</footer>\n';
instr = instr.replace('Open the Builder</a>', () => 'Open the Builder</a>\n  ' + navHtml);
instr = instr.replace('</body>', () => footerHtml + '</body>');
const lightInstrCss = `
  * { box-sizing: border-box; }
  body { margin: 0; font-family: Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #fbfbfb; color: #5c5c5c; line-height: 1.7; zoom: ${args.scale || 1.15}; }
  header { background: #ffffff; border-bottom: 1px solid #dfe3e8; padding: 30px 20px 34px; text-align: center; }
  .logo { display: block; max-width: 230px; height: auto; margin: 0 auto 22px; }
  h1 { margin: 0; font-size: 30px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.02em; color: #171717; padding-bottom: 14px; position: relative; }
  h1::after, h2::after { content: ""; position: absolute; bottom: 0; width: 56px; height: 3px; background: #e02424; border-radius: 2px; }
  h1::after { left: 50%; transform: translateX(-50%); }
  h2::after { left: 0; }
  header p { margin: 14px 0 0; color: #5c5c5c; font-size: 17px; }
  .btn { display: inline-block; margin-top: 22px; padding: 16px 40px; background: #232323; color: #ffffff; border: 1px solid #232323; border-radius: 3px; text-decoration: none; font-weight: 600; text-transform: uppercase; letter-spacing: 0.06em; font-size: 16px; }
  .btn:hover { background: #c16452; border-color: #c16452; }
  nav.jump { display: flex; flex-wrap: wrap; gap: 8px; justify-content: center; margin-top: 24px; }
  nav.jump a { padding: 6px 14px; border: 1px solid #dfe3e8; border-radius: 999px; font-size: 13px; color: #232323; text-decoration: none; background: #ffffff; }
  nav.jump a:hover { border-color: #c16452; color: #c16452; }
  main { max-width: 820px; margin: 0 auto; padding: 10px 20px 50px; }
  .card { border-top: 1px solid #dfe3e8; padding: 30px 0 12px; scroll-margin-top: 12px; }
  .card:first-child { border-top: 0; }
  .tag { display: block; font-size: 12px; font-weight: 600; letter-spacing: 0.12em; text-transform: uppercase; color: #c16452; margin-bottom: 6px; }
  h2 { margin: 0 0 14px; font-size: 22px; font-weight: 600; text-transform: uppercase; color: #171717; padding-bottom: 12px; position: relative; }
  p, ul, ol { color: #5c5c5c; }
  p { margin: 0 0 10px; }
  ul, ol { margin: 0 0 10px 20px; padding: 0; }
  li { margin-bottom: 5px; }
  b { color: #171717; }
  code { background: #f2f2f2; color: #232323; padding: 1px 6px; border-radius: 3px; font-size: 0.92em; }
  .card.warn { background: #fff6e0; border: 1px solid #f0d28a; border-left: 4px solid #e02424; border-radius: 4px; padding: 22px 24px 14px; margin: 26px 0 8px; }
  a { color: #c16452; }
  footer { background: #0b1a3a; color: #ffffff; text-align: center; padding: 26px 20px; }
  footer a { color: #ffffff; }
`;
const darkNavCss = `
  nav.jump { display: flex; flex-wrap: wrap; gap: 8px; justify-content: center; margin-top: 18px; }
  nav.jump a { padding: 5px 12px; border: 1px solid #33376b; border-radius: 999px; font-size: 12px; color: ${gold}; text-decoration: none; }
  footer { text-align: center; padding: 20px; border-top: 1px solid #2a2d5a; color: #b4b9dc; font-size: 14px; }
`;
if (light) {
  instr = instr.replace(/<style>[\s\S]*?<\/style>/, () => '<style>' + lightInstrCss + '</style>');
  instr = instr.replace('<link', '<link').replace('</title>', () => '</title>\n<link rel="preconnect" href="https://fonts.googleapis.com"><link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">');
  if (args.logo) instr = instr.replace('<header>\n', () => '<header>\n  <img class="logo" src="' + args.logo + '" alt="' + vendor + '">\n');
  instr = instr.split('#22c55e').join('#15803d');
} else {
  instr = instr.replace('</style>', () => darkNavCss + '</style>');
}
fs.mkdirSync(path.dirname(out), { recursive: true });
fs.writeFileSync(path.join(path.dirname(out), instrFile), instr, 'utf8');
console.log('Wrote ' + path.join(path.dirname(out), instrFile));
fs.writeFileSync(out, html, 'utf8');
console.log('Wrote ' + out + ' with ' + presets.length + ' presets:\n  - ' + presets.map(p => p.name).join('\n  - '));
