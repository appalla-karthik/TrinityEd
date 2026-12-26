const { copyFileSync } = require('node:fs');
for (const [source, target] of [
  ['chart.js/dist/chart.umd.js', 'chart.umd.js'],
  ['chart.js/LICENSE.md', 'chart.LICENSE.md'],
  ['material-icons/iconfont/material-icons.woff2', 'material-icons.woff2'],
  ['material-icons/LICENSE', 'icons.LICENSE'],
  ['tailwindcss/LICENSE', 'tailwind.LICENSE'],
]) copyFileSync('node_modules/' + source, 'static/desktop/' + target);
