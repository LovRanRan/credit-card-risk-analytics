"""Check the packaged TWB structure against pinned Tableau reference XSDs."""

import hashlib
import tempfile
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile

from lxml import etree as xml

ROOT = Path(__file__).resolve().parents[1]
REV = "40ed4ca1a86996d6e57af1cdb95145e8696bab3c"
BASE = f"https://raw.githubusercontent.com/tableau/tableau-document-schemas/{REV}/schemas"
HASHES = {
    1: "b3ea84e21f051e07b98f071128f249d484b8dc16482e0d69222b4ecb01d532f1",
    3: "0cc55a5aafc229be6e380fc664881b7f05b625b88c94a9b7265aa5c4a5be69b9",
}
XS = "http://www.w3.org/2001/XMLSchema"
# The public files import two namespaces without schema locations. No TWB
# attribute in this project uses either. Bind only their referenced definitions.
IMPORTS = {
    "http://www.tableausoftware.com/xml/user": '<xs:attributeGroup name="UserAttributes-AG"/>',
    "http://www.w3.org/XML/1998/namespace": '<xs:attribute name="base" type="xs:anyURI"/>',
}


def schema(release, folder):
    url = f"{BASE}/2026_{release}/twb_2026.{release}.0.xsd"
    with urlopen(url, timeout=60) as response:
        data = response.read()
    assert hashlib.sha256(data).hexdigest() == HASHES[release]
    root = xml.fromstring(data)
    for i, dependency in enumerate(root.findall(f"{{{XS}}}import")):
        ns = dependency.get("namespace")
        local = folder / f"namespace{i}.xsd"
        local.write_text(f'<xs:schema xmlns:xs="{XS}" targetNamespace="{ns}">{IMPORTS[ns]}</xs:schema>')
        dependency.set("schemaLocation", local.as_uri())
    return xml.XMLSchema(root)


if __name__ == "__main__":
    (package,) = (ROOT / "tableau").glob("*.twbx")
    with ZipFile(package) as z:
        doc = xml.fromstring(z.read(package.stem + ".twb"))
    assert not any(name.startswith("{") for el in doc.iter() for name in el.attrib)
    with tempfile.TemporaryDirectory() as tmp:
        for version in HASHES:
            schema(version, Path(tmp)).assertValid(doc)
            print(f"Passed 2026.{version} XSD structure checks. Native rendering is outside this test.")
