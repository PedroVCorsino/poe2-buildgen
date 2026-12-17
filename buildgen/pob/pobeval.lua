function pob_setup(level, gemText, itemList)
  newBuild()
  build.characterLevel = level
  build.characterLevelAutoMode = false
  for i = 1, #itemList, 2 do
    local slotName, raw = itemList[i], itemList[i + 1]
    local item = new("Item"):Item(raw)
    item:NormaliseQuality()
    build.itemsTab:AddItem(item, true)
    build.itemsTab.slots[slotName]:SetSelItemId(item.id)
  end
  build.itemsTab:PopulateSlots()
  build.skillsTab:PasteSocketGroup(gemText)
  build.mainSocketGroup = 1
  build.buildFlag = true
  runCallback("OnFrame")
end
function pob_tree(className, hashCsv, level)
  local list = {}
  for id in hashCsv:gmatch("%d+") do list[#list + 1] = tonumber(id) end
  build.spec:ImportFromNodeList(className, nil, nil, 0, list, {}, {}, {}, nil)
  build.characterLevel = level
  build.buildFlag = true
  runCallback("OnFrame")
  local o = build.calcsTab.mainOutput
  local alloc = 0
  for _ in pairs(build.spec.allocNodes) do alloc = alloc + 1 end
  return o.TotalDPS or 0, o.CombinedDPS or 0, o.Life or 0, o.Armour or 0, o.TotalEHP or 0, alloc,
         build.calcsTab.mainEnv and build.calcsTab.mainEnv.player.mainSkill and build.calcsTab.mainEnv.player.mainSkill.activeEffect.grantedEffect.name or "?"
end
