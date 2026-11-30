import xml.etree.ElementTree as ET

NS = 'http://soap.sforce.com/2006/04/metadata'
ET.register_namespace('', NS)

def parse_pkg(path):
    tree = ET.parse(path)
    root = tree.getroot()
    members = {}
    for types_el in root.findall('{%s}types' % NS):
        name_el = types_el.find('{%s}name' % NS)
        if name_el is None:
            continue
        t = name_el.text
        members[t] = set()
        for m in types_el.findall('{%s}members' % NS):
            members[t].add(m.text)
    return members

validate = parse_pkg('packagevalidate.xml')
deploy   = parse_pkg('packagedeploy.xml')

# Build missing: types+members in validate but not in deploy
missing = {}
for t in validate:
    if t in deploy:
        diff = validate[t] - deploy[t]
        if diff:
            missing[t] = sorted(diff)
    else:
        missing[t] = sorted(validate[t])

# Build output package.xml
root = ET.Element('{%s}Package' % NS)
for t in sorted(missing.keys()):
    types_el = ET.SubElement(root, '{%s}types' % NS)
    for m in missing[t]:
        m_el = ET.SubElement(types_el, '{%s}members' % NS)
        m_el.text = m
    name_el = ET.SubElement(types_el, '{%s}name' % NS)
    name_el.text = t

ver_el = ET.SubElement(root, '{%s}version' % NS)
ver_el.text = '67.0'

tree = ET.ElementTree(root)
ET.indent(tree, space='    ')
with open('package_missing.xml', 'wb') as f:
    tree.write(f, encoding='utf-8', xml_declaration=True)

total = sum(len(v) for v in missing.values())
print('Missing package written to package_missing.xml')
print('Types: %d, Total members: %d' % (len(missing), total))
for t in sorted(missing.keys()):
    print('  %s: %d members' % (t, len(missing[t])))
