/* A failed or incomplete helper reply must never replace the working library. */
function read(out, code, fields, cache, current) {
    if (code !== 0) return null
    // Focus changes and download polls often return the identical reply.
    // Only reuse a reply that has already passed every check below.
    if (cache.text && out === cache.text) return current
    try {
        const pages = []
        const items = readPages(out, cache, current, pages)
        // Qt Quick's Set scans earlier entries on large library refreshes.
        // IDs are strings. A null prototype keeps even "__proto__" a normal key.
        const ids = Object.create(null)
        if (!Array.isArray(items) || !items.every(item => {
            if (!item || !fields.every(field => typeof item[field] === "string")
                    || item.id === "" || item.name === "" || ids[item.id] === true) return false
            ids[item.id] = true
            return true
        })) return null
        // A helper can also change the JSON formatting without changing
        // the library. Entries are flat records of strings, numbers and flags.
        const same = current && items.length === current.length && items.every((row, i) => {
            const old = current[i]
            if (old === row) return true
            const keys = Object.keys(row)
            return keys.length === Object.keys(old).length && keys.every(k => row[k] === old[k])
        })
        cache.text = out
        cache.pages = pages
        return same ? current : items
    } catch (e) {
        return null
    }
}

function add(groups, key, item) {
    if (!groups[key]) groups[key] = []
    groups[key].push(item)
}

// Without accents or capitals on either side: "etretat" finds "Étretat".
function fold(text) {
    return text.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase()
}

// Keep one sorted section per window. Build search keys only when someone
// types, and reuse the result array while the same tiles still match.
function search(items, details) {
    let names, descriptions
    let previous = items
    return function(words) {
        if (!words) {
            previous = items
            return items
        }
        if (!names) {
            names = items.map(item => fold(item.name))
            if (details) descriptions = items.map(item => {
                const detail = fold(item.detail)
                if (!item.aliases || typeof item.aliases !== "string") return detail
                const aliases = fold(item.aliases)
                return detail + "\n" + aliases + "\n" + aliases.replace(/ /g, "")
            })
        }
        const found = items.filter((item, i) => names[i].includes(words)
                                   || (details && descriptions[i].includes(words)))
        if (found.length === previous.length && found.every((item, i) => item === previous[i]))
            return previous
        previous = found
        return found
    }
}

// A changed model resets GridView's selection and scroll offset. Keep the
// keyboard selection and the top visible tile independently by stable ID.
function place(grid, items) {
    const top = grid.indexAt((Math.floor(grid.columns / 2) + 0.5) * grid.cellWidth, grid.contentY + 1)
    const selected = items[grid.currentIndex]
    // The recent shelf is part of the scroll range above the first row.
    // Its height can change independently of the covers.
    const header = grid.headerItem ? grid.headerItem.height : 0
    return { selected: selected && selected.id, first: grid.atYBeginning,
             top: items[top] && items[top].id, row: Math.floor(top / grid.columns),
             y: grid.contentY - grid.originY - header }
}

function restore(grid, items, saved) {
    grid.forceLayout()
    grid.currentIndex = saved.selected ? items.findIndex(item => item.id === saved.selected) : -1
    if (saved.first || !items.length) {
        grid.positionViewAtBeginning()
        return
    }
    const top = saved.top ? items.findIndex(item => item.id === saved.top) : -1
    const shift = top < 0 ? 0 : Math.floor(top / grid.columns) - saved.row
    const header = grid.headerItem ? grid.headerItem.height : 0
    grid.contentY = grid.originY + header + saved.y + shift * grid.cellHeight
    grid.returnToBounds()
}

// A tab between blocks lets us compare serialized data before parsing.
// Each block must parse independently. Keep the whole-array path for other
// JSON layouts and only commit offsets after the entire result is validated.
function readPages(out, cache, current, pages) {
    if (!out.startsWith("[") || !out.endsWith("]\n") || !out.includes(",\t"))
        return JSON.parse(out)
    const blocks = out.slice(1, -2).split(",\t")
    const prior = cache.text && cache.pages.length ? cache.text.slice(1, -2).split(",\t") : []
    const items = []
    for (let i = 0; i < blocks.length; ++i) {
        const block = blocks[i]
        if (block === prior[i]) {
            for (let j = i ? cache.pages[i - 1] : 0; j < cache.pages[i]; ++j)
                items.push(current[j])
        } else {
            if (!block.startsWith("{") || !block.endsWith("}")) {
                pages.length = 0
                return JSON.parse(out)
            }
            let rows
            try {
                rows = JSON.parse("[" + block + "]")
            } catch (_) {
                // Older clients may use tabs inside nested structures.
                pages.length = 0
                return JSON.parse(out)
            }
            for (const row of rows) items.push(row)
        }
        pages.push(items.length)
    }
    return items
}
