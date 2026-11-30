import xml.etree.ElementTree as ET

NS = 'http://soap.sforce.com/2006/04/metadata'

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

only_in_validate_types = set(validate.keys()) - set(deploy.keys())

missing_members = {}
for t in validate:
    if t in deploy:
        diff = validate[t] - deploy[t]
        if diff:
            missing_members[t] = sorted(diff)
    else:
        missing_members[t] = sorted(validate[t])

print('=== TYPES ONLY IN packagevalidate.xml ===')
for t in sorted(only_in_validate_types):
    print('  %s  (%d members)' % (t, len(validate[t])))

print()
print('=== MEMBERS MISSING FROM packagedeploy.xml (by type) ===')
total = 0
for t in sorted(missing_members.keys()):
    print('  [%s]  %d missing' % (t, len(missing_members[t])))
    for m in missing_members[t][:5]:
        print('    - %s' % m)
    if len(missing_members[t]) > 5:
        print('    ... and %d more' % (len(missing_members[t])-5))
    total += len(missing_members[t])
print('Total missing members: %d' % total)
