-- Permit only the native line break corresponding to the package's table markup.
local function table_break(inline)
  if inline.format == 'html' and (inline.text == '<br>' or inline.text == '<br />') then
    return pandoc.LineBreak()
  end
end

local function reject_raw(element)
  error('unexpected raw ' .. element.format .. ' in blueprint Markdown')
end

return {
  {Table = function (table)
    return table:walk {RawInline = table_break}
  end},
  {RawInline = reject_raw, RawBlock = reject_raw,
   Meta = function (meta)
     for key in pairs(meta) do
       if key ~= 'title' and key ~= 'lang' then
         error('unexpected blueprint document metadata: ' .. key)
       end
     end
     if not meta.title or pandoc.utils.stringify(meta.title) == '' then
       error('blueprint document is missing a title')
     end
     if not meta.lang or pandoc.utils.stringify(meta.lang) ~= 'en-US' then
       error('blueprint document language must be en-US')
     end
   end},
}
