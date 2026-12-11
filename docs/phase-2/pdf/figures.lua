-- Turn "image paragraph + *Figure N. ...* paragraph" into one figure with that caption,
-- so image and caption stay together on the page. Tall images are capped in height.
local function single_image(b)
  if b.t ~= "Para" or #b.content ~= 1 then return nil end
  local c = b.content[1]
  if c.t == "Image" then return c end
end
local function emph_caption(b)
  if b and b.t == "Para" and #b.content == 1 and b.content[1].t == "Emph" then
    return b.content[1].content
  end
end
function Blocks(blocks)
  local out, i = pandoc.Blocks{}, 1
  while i <= #blocks do
    local img = single_image(blocks[i])
    local cap = img and emph_caption(blocks[i + 1])
    if img and cap then
      local first = pandoc.utils.stringify(cap):match("^(Figure %d+%.)")
      local inl = pandoc.Inlines(cap)
      if first then  -- make "Figure N." bold
        local rest = pandoc.utils.stringify(cap):sub(#first + 2)
        inl = pandoc.Inlines{pandoc.Strong(first), pandoc.Space(), pandoc.Str(rest)}
      end
      -- tall images (portrait maps) are narrower so they fit on a page with some text
      local tall = img.src:match("region_sites_map")
      img.attributes["width"] = img.attributes["width"] or (tall and "74%" or "100%")
      out:insert(pandoc.Figure(pandoc.Plain{img}, {pandoc.Plain(inl)}))
      i = i + 2
    else
      out:insert(blocks[i]); i = i + 1
    end
  end
  return out
end

-- Tables whose first column is "Date": give that column enough width for YYYY-MM-DD.
function Table(t)
  local head = t.head.rows[1]
  if head and pandoc.utils.stringify(head.cells[1].contents) == "Date" and #t.colspecs == 3 then
    t.colspecs[1][2] = 0.14; t.colspecs[2][2] = 0.42; t.colspecs[3][2] = 0.42
  end
  return t
end

-- Obsidian [[wikilinks]] → the note's file name in monospace (no dead links in the PDF).
function Link(l)
  if l.classes:includes("wikilink") then return pandoc.Code(l.target .. ".md") end
end
