// Render the staged chart with the pinned Vega APIs and a CSV-only loader.
'use strict';

const fs = require('node:fs');

const modules = '/toolchain/render-js/node_modules';
const vega = require(`${modules}/vega`);
const vegaLite = require(`${modules}/vega-lite`);
const [source, csv, output] = process.argv.slice(2);
const csvURL = `../data/${csv}`;
const maxBytes = 16 * 1024 * 1024;

function readInput(path) {
    const fd = fs.openSync(path, fs.constants.O_RDONLY | fs.constants.O_NOFOLLOW | fs.constants.O_NONBLOCK);
    try {
        const info = fs.fstatSync(fd);
        if (!info.isFile() || info.size > maxBytes) throw new Error(`invalid staged input: ${path}`);
        // The stage is mounted read-only; its publisher checked the bound before staging.
        return fs.readFileSync(fd, 'utf8');
    } finally {
        fs.closeSync(fd);
    }
}

function checkResources(spec) {
    if (spec?.data?.url !== csvURL || spec?.data?.format?.type !== 'csv') {
        throw new Error(`chart data must be the authorized CSV ${csvURL}`);
    }
    const pending = [spec];
    while (pending.length) {
        const value = pending.pop();
        if (value === null || typeof value !== 'object') continue;
        for (const [key, child] of Object.entries(value)) {
            // This includes nested layer data and transform.lookup.from.data.
            if (key === 'url' && value !== spec.data) throw new Error('unexpected nested chart resource URL');
            pending.push(child);
        }
    }
}

async function render() {
    if (vega.version !== '5.33.0' || vegaLite.version !== '5.21.0') {
        throw new Error('expected Vega 5.33.0 and Vega-Lite 5.21.0');
    }
    if (!/^[2-5]-[a-z0-9-]+\.csv$/.test(csv)) throw new Error(`invalid staged CSV name: ${csv}`);
    const spec = JSON.parse(readInput(source));
    checkResources(spec);
    const failures = [];
    const logger = vega.logger(vega.Warn, undefined, (_method, level, args) => {
        failures.push(`${level}: ${Array.from(args).join(' ')}`);
    });
    const loader = {
        async load(url) {
            try {
                if (url !== csvURL) throw new Error(`unexpected chart resource: ${url}`);
                return readInput(`/input/data/${csv}`);
            } catch (error) {
                failures.push(error.message);
                throw error;
            }
        },
        async sanitize(url) {
            const error = new Error(`chart images and links are not allowed: ${url}`);
            failures.push(error.message);
            throw error;
        },
    };
    vega.setRandom(vega.randomLCG(0));
    const graph = vegaLite.compile(spec, {logger}).spec;
    const view = new vega.View(vega.parse(graph), {loader, logger, renderer: 'none'});
    try {
        const svg = await view.toSVG();
        if (failures.length) throw new Error(failures.join('\n'));
        fs.writeFileSync(output, svg, {flag: 'wx'});
    } finally {
        view.finalize();
    }
}

render().catch(error => {
    console.error(error.message);
    process.exitCode = 1;
});
