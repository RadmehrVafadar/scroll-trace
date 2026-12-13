"""Verified Vesuvius Challenge CT volumes and manual instance labels."""

import gzip
import hashlib
import os
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CUBE = "01744_02256_04048"
SIZE = 256
SOURCE = (
    "https://dl.ash2txt.org/full-scrolls/Scroll1/PHercParis4.volpkg/"
    "volumetric-instance-labels/instance-labels-harmonized/"
)
HASHES = {
    CUBE: {
        "volume": "3041f5bd3bf5b9d3d68be6a65934c39664d04c2f221ca23561bde0d1376ee110",
        "mask": "5925bff9b6bd5398504bc2aa67621a0632fcadf3d4b2638055e1d4dd7b781e64",
    },
    "07376_03024_04048": {
        "volume": "506b7376cc1e8db240a460ec704dcac06d79ac2a043d92444984633783cfd6dc",
        "mask": "9eb0b7482a473db43992723d2e87e99d9bfde1551682a1756cdf4c2d85f769c2",
    },
    "10192_03792_03792": {
        "volume": "70b67707d5af8fa34577631692baa693812c62397616867781f6c8f4bdc63d2c",
        "mask": "611668636b2c7bb272d11c5f261279d4e1f5b82c229fa4df9be1bb06e4b4b9e8",
    },
    "00064_02664_04304": {
        "volume": "d79abf2aa30a2a51a099c4e9787bc2c5de083ba8d09e38da98f9f6f40e859a0f",
        "mask": "8377d185839da8fb3b7758118d6807556e9fe8de993ef9b85a61438150027c28",
    },
    "08400_04304_03280": {
        "volume": "d2fe39d99bc886618e49eb24c46374732b4e5c59f47adab6803542ccc7e7ebcc",
        "mask": "5228ab264ad7af435ed760ed744b0bae0a19f95ccc008c9aded47c02747d28b4",
    },
    "00768_02152_03536": {
        "volume": "25f93185444ebe9133b867566bc64cb3c7e0a0d1ec0bf2fc06ff45d0a73992eb",
        "mask": "9bf0863995c711cab4d2514b9b2fd4fd953514e17fe343970fc4fc1667ae50a3",
    },
    "09168_02512_02768": {
        "volume": "bb624fed515e49a25a24eb88dd53a8d5292d1878df9581a9401ab1f14fa500f8",
        "mask": "1b808d95e661752737152b7f3b9cc55f20d46fa4612da56d045c6aae167f860f",
    },
    "02256_02000_02000": {
        "volume": "3e3e69713a71a270aa3907159d31f5c6698017eb72bd60ba2bfb4fbf58bbc251",
        "mask": "eb07ead884b774d2a9db1df6cb39e0708bb3f9583bef9f52c96a7ca7857b700a",
    },
    "01024_02152_04048": {
        "volume": "f31d9374d7d2be4eba85a96fc241c5e20072540ec1bb98fd1227ff1b7b4f65bb",
        "mask": "368ee5ad0080a5a2155406fdca5c43070758af70b71f653b0fb1dc195e4b3daa",
    },
    "02000_02000_02000": {
        "volume": "3725a0283223ba3eadc3faebfe9ee16897e20c836786d58a5a07000bd88f9322",
        "mask": "ae0856d3953d3560f6bcfdb76c46555fd560fac66100e76028cf6bce2bef5223",
    },
    "00000_02408_04560": {
        "volume": "525f7d715682725efdfa5e1e2310db86c1e3482cf6040c8ad66e910d0d676fba",
        "mask": "c910872a7bd7e78ce938f757c6497cf66bea51a1f7d9d78d877345660339d8c7",
    },
    "02256_02512_04816": {
        "volume": "b8cf9539fad5ec079d1766e1a080cf98bd2d430626093f6d0e221177bd9a63a5",
        "mask": "a09964944e118505d0a01aba48104a32d43848e0b065e9b925e4d9d97270885a",
    },
    "07632_03024_04304": {
        "volume": "df4742698de2200213f529119caef600f2020304433c253f59a98d291bfad59b",
        "mask": "9652cbd2222780b3e74810947e4e81b235319da21235bc2f5244287b1a20da47",
    },
    "08656_04304_04048": {
        "volume": "335710e8f1de07ea9f7496ad873ea022330b963b55d338e0b0894f7e71e67765",
        "mask": "b17a6ce5338fc0af07576f047691d7ef30a8a827498e36fd1eca522ce60ee1e6",
    },
    "10448_02512_02256": {
        "volume": "244eff5556a2ad546b5d0a758913ec2ade57a79ecd3d94833eb939ea9ba5deec",
        "mask": "89f5d026e885ef12d0ed205ef3adc5a7650dd1755bdbdff307990f7aa8566110",
    },
}


# Disjoint follow-up cubes in selection order. Six include a native reference mask.
SURFACE_TEST = {
    "00768_02408_03536": {
        "volume": "1941787d04be20025d9ddfd68f2f1d81aa82fb43e24a1592a0e1d876c1d1af8f",
        "mask": "44066072741760d2a7c633c9f22194bc2c613a25866a55dc775da419363fedd0",
    },
    "01024_02152_04304": {
        "volume": "81fcd370dbc30f42907c11cefa66e271ab9d709a33481b810787508a9043fc19",
        "mask": "12d060bbbda086841ae1d2857a338269131843db9ce51bb950c89d167ef5e0e6",
    },
    "01744_02512_03024": {
        "volume": "56c64ea4c6447ea2f58d730d2ca9ceeb20389c752540aea6affe83e2d9e5f847",
        "mask": "a771c70fd3fc901ba37620b73b4e341814d3eff69769813ef88025034651b34f",
        "semantic": "04ad02f959b8f46fae1a8f8f54d0465a90faa076b317b141cb3b0840ff801f65",
    },
    "02000_02512_02256": {
        "volume": "91853733dd8a9373ac3886cd3d59e4bcb26f2551291a73fee86e76ea598deae8",
        "mask": "d9787f100cdca3471fb01991e09290a7a668df00261b6427d9ee60d5a198a2de",
        "semantic": "d88a1e092f2b1ba93348d74d7d6664e13c2ea722a6c0b041b665254bb9b6a42e",
    },
    "07376_03024_04304": {
        "volume": "c78cf9c928b9d0f6bd9bd53d108daf2173b74cbb8d3cdcd2c73ef8768cf98cc4",
        "mask": "9b952f2c24549f7c369c4e5a0bbcf69bb3dda57009ea213fe64b9c92534f86be",
        "semantic": "2a3c9f8679ce768bab28fc1a17e71459623787d0d5928bf92b64744c441a95d6",
    },
    "08400_04304_03024": {
        "volume": "e6ca741b221a5e67fc90b1488f063b200a16fb245bf0c2dce4e09c22a7fcbc74",
        "mask": "e05debd8c3c41a7b8ca0a59702ef216fdafdf80493620c8fb01eb270ea37924c",
        "semantic": "6f68a18a276ade402e482db60ab0c32a89894c695a1792274b530ba30ee94635",
    },
    "09168_02768_02768": {
        "volume": "84af7ecd9c9457c311f6a9da3cf936c5e0ce938874987df426549680bb760ff9",
        "mask": "6e6cf0053d7c530e5b8315ad54fe27517757baa11009b2527bc5b626f41502a0",
        "semantic": "496a332e1bd3cd021163d291dd55bc7929689ee25fce4d0e37a72418be3b2537",
    },
    "10192_03024_05072": {
        "volume": "87a428c421aa94a70755a1d51980726d80a071d9fb62ad870eaa8300174c928f",
        "mask": "ed6f573accac92af73aed6fec3dcfe5c29264b453505a580a107ef0ddb44a4f8",
        "semantic": "6602d85f0abcfd596f672b2fb4ba14716529d5e60217c5ad7830d875a5b456eb",
    },
    "10448_04048_03280": {
        "volume": "54bca7623107caa2028239df3c5f894f2d42a1a414641186ce224e1ccc487535",
        "mask": "f97b03204c09c8a8daeebd5a7f9242d6ca864b28ce5e50924d0894d3e3e3d13a",
    },
    "10192_03024_03024": {
        "volume": "787f6e1d5227e93366a9abe683ed31dfbaee0244bb1492dc03b7580bbd3b0203",
        "mask": "a6c0e844aefd805befec6b04b7a297a62af4e56aac18ad2116ff4f3785028e93",
    },
    "10192_03792_02512": {
        "volume": "785c13625081516f3dab9840e7ef5be470dc02768dc8a1bc2f9b411d8e82bb8d",
        "mask": "fdf1740a5a34a2370a006c698b0b1672e9a68e2767501aab8774d359ed408f6a",
    },
    "10192_04048_04560": {
        "volume": "83c8d00c00e565613f0d6d121d279db7f3ebda40c09e460a424ad704e17420cf",
        "mask": "b36529b8c713d9af5ab4b4f4bda37d572667067b70a9880afdbfd614474c4aa5",
    },
    "10192_04560_03792": {
        "volume": "8e08cc5330b1396f20aeef32dba2d17851843d5ddc547ee6f8bf7b34c11ec876",
        "mask": "37f3ff09b7d09ed65d76de914e5b6c517d2aa2a52088489070cd176c732409eb",
    },
    "01744_02000_04816": {
        "volume": "029609cbcaa5ebd67c0d3c996aa34b6088197f265c0ca0d933e03f537ab13d54",
        "mask": "bfa65e966c2d5fab695a219dc18a5421a3d216ee0a5ed6908a04e649f79b2cf0",
    },
    "10192_04560_03024": {
        "volume": "992b5644f64a7cb3b167803510aa957cfc540934acc73005c5ad4ee01a16cf4f",
        "mask": "e55dd31fe55f02c19bc38ed5bd8e0c18ec3cd9a20cbddb741cce9d2f2cff93e2",
    },
    "01744_02512_04560": {
        "volume": "40293c9826003c8520c08b161d9179e987f387b91db1aa1875b6f57489af7fcc",
        "mask": "5f2d2282649bdf354e470707e78d5fcd81269ee65f837f7f7c2d0efe7dd11642",
    },
    "10192_03024_02256": {
        "volume": "236e68aa99d3baffd2e9a103c7c39d9340c4ac4a9fe008929f8892210ba73932",
        "mask": "1f28416008f4e8293271b25da19689bdfc7498105cd7a658f3bd368384cc30c0",
    },
    "10192_03280_03536": {
        "volume": "a19ca75b77bd50788ecb3f9fb801cd24e8ebba7761c887ed4bce393d1f3a43f3",
        "mask": "7a566d66fcccec31ef6b5604f1613d8a7bb78727138bbb6d36cea187a7dfade3",
    },
    "10192_03792_05072": {
        "volume": "77dcd9f31ff405616440cf0a548c3b7ad5f2f9caaff46c7b90735bde65edc560",
        "mask": "3478b8f1ed4e9584268b2c9c474b0e449a896a5f4f5326880f377935777d27da",
    },
    "01744_02512_05072": {
        "volume": "b697c614069e3a89c8d524d8b61b31500436fb09124ae93585311e02d5410201",
        "mask": "c2618a1624a337a9acba693a8faaf4dd4435eaeb8c4272394c4b2a5b1905b422",
    },
}
HASHES.update(SURFACE_TEST)


def cube_bytes(cache: Path, kind: str, offline: bool, cube: str = CUBE) -> bytes:
    name = f"{cube}_{kind}.nrrd"
    path = cache / name
    if path.exists():
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() == HASHES[cube][kind]:
            return raw
        raise ValueError(
            f"Checksum mismatch in {path}. Remove that cache file and rebuild."
        )
    if offline:
        raise FileNotFoundError(
            f"Missing {path}. Run once without --offline to fetch it."
        )

    print(f"Downloading {name} from the Vesuvius Challenge...", flush=True)
    with urllib.request.urlopen(f"{SOURCE}{cube}/{name}", timeout=90) as response:
        raw = response.read()
    if hashlib.sha256(raw).hexdigest() != HASHES[cube][kind]:
        raise ValueError(f"Checksum mismatch in downloaded {name}.")
    cache.mkdir(parents=True, exist_ok=True)
    atomic_write(path, raw)
    return raw


def atomic_write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
    try:
        temp.write_bytes(content)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def unpack_nrrd(raw: bytes, kind: str) -> bytes:
    header, payload = raw.split(b"\n\n", 1)
    fields = dict(
        line.split(": ", 1)
        for line in header.decode("ascii").splitlines()
        if ": " in line
    )
    voxel_type = fields.get("type")
    if voxel_type == "unsigned short":
        voxel_type = "uint16"
    allowed = ("uint8", "unsigned char", "uint16") if kind == "volume" else ("uint16",)
    unit = 2 if voxel_type == "uint16" else 1
    if (
        fields.get("sizes") != f"{SIZE} {SIZE} {SIZE}"
        or voxel_type not in allowed
        or fields.get("encoding") not in ("gzip", "raw")
        or (unit == 2 and fields.get("endian") != "little")
    ):
        raise ValueError("Unexpected source NRRD layout.")
    voxels = gzip.decompress(payload) if fields["encoding"] == "gzip" else payload
    if len(voxels) != SIZE**3 * unit:
        raise ValueError("Incomplete NRRD voxel payload.")
    # The tracker and its fitted texture model operate on the full uint8 scale.
    return voxels[1::2] if kind == "volume" and unit == 2 else voxels
