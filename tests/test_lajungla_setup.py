"""Synthetic setup transactions; author: matymeatboy. No real game assets."""
import hashlib
import struct
import sys
from pathlib import Path

import pytest
from Crypto.Cipher import AES
from Crypto.Hash import CMAC

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import lajungla_setup as setup
from test_lajungla_content import make_pkg

BASE = 'UP9000-NPUA80523_00-BASEFIXTURE00000'
DLC = 'UP9000-NPUA80523_00-DLCFIXTURE000000'
ELF = bytearray(b'\x7fELF\x02\x02' + bytes(58))
struct.pack_into('>H', ELF, 18, 21)
struct.pack_into('>H', ELF, 52, 64)
ELF = bytes(ELF)


@pytest.fixture
def inputs(tmp_path, monkeypatch):
    base = make_pkg(tmp_path/'base.pkg', [('USRDIR/EBOOT.BIN', b'synthetic-self'),
                    ('USRDIR/data/base', b'base'), ('PARAM.SFO', b'synthetic-sfo')], content_id=BASE)
    licenses = tmp_path/'licenses'
    licenses.mkdir()
    tool = tmp_path/'tool'/'rpcs3.exe'
    tool.parent.mkdir()
    tool.write_bytes(b'never executed')
    monkeypatch.setattr(setup, 'decrypt_self', lambda data, key=None: ELF)
    monkeypatch.setattr(setup, 'EXPECTED_ELF_SHA256', hashlib.sha256(ELF).hexdigest())
    return tmp_path/'game', base, licenses, tool


def test_initial_then_identity_noop_and_separate_saves(inputs):
    root, base, licenses, tool = inputs
    result = setup.prepare(root, [base], licenses, tool)
    mounted = root/'mounted'
    assert (mounted/'USRDIR/data/base').read_bytes() == b'base'
    assert (mounted/'EBOOT.ELF').read_bytes() == ELF
    assert result['changed'] is True
    (root/'savedata'/'slot').write_bytes(b'private save')
    before = (mounted/'EBOOT.ELF').stat().st_mtime_ns
    result = setup.prepare(root, [base], licenses, tool)
    assert result['changed'] is False
    assert (mounted/'EBOOT.ELF').stat().st_mtime_ns == before
    assert (root/'savedata'/'slot').read_bytes() == b'private save'


def test_incremental_dlc_and_original_protection(inputs, tmp_path):
    root, base, licenses, tool = inputs
    setup.prepare(root, [base], licenses, tool)
    dlc = make_pkg(tmp_path/'dlc.pkg', [('USRDIR/data/dlc/animal', b'animal')], content_id=DLC)
    assert setup.prepare(root, [dlc], licenses, tool)['changed']
    (root/'mounted/USRDIR/data/base').write_bytes(b'consumer changed it')
    assert (root/'packages'/BASE/'content/USRDIR/data/base').read_bytes() == b'base'
    assert (root/'mounted/USRDIR/data/dlc/animal').read_bytes() == b'animal'


@pytest.mark.parametrize('name', ['USRDIR/data/dlc/base', 'USRDIR/plugin.sprx', 'USRDIR/data/dlc/code.dll'])
def test_conflicts_and_executable_dlc_keep_old_mount(inputs, tmp_path, name):
    root, base, licenses, tool = inputs
    if name.endswith('/base'):
        base = make_pkg(base, [('USRDIR/EBOOT.BIN', b'self'),
                              ('USRDIR/data/dlc/base', b'original')], content_id=BASE)
    setup.prepare(root, [base], licenses, tool)
    dlc = make_pkg(tmp_path/'dlc.pkg', [(name, b'new')], content_id=DLC)
    with pytest.raises(setup.SetupError):
        setup.prepare(root, [dlc], licenses, tool)
    assert not (root/'mounted'/name).exists() or (root/'mounted'/name).read_bytes() == b'original'
    assert (root/'mounted/EBOOT.ELF').read_bytes() == ELF


def edat(rap, cid=DLC):
    header = bytearray(0xb0)
    header[:4] = b'NPD\0'
    struct.pack_into('>II', header, 4, 3, 2)
    header[0x10:0x10+len(cid)] = cid.encode()
    struct.pack_into('>I', header, 0x80, 0x3c)
    key = AES.new(setup.EDAT_KEY0, AES.MODE_CBC, bytes(16)).decrypt(setup.rap_to_klicensee(rap))
    header[0xa0:0xb0] = CMAC.new(key, bytes(header[:0xa0]), ciphermod=AES).digest()
    return bytes(header)


def test_license_matching_ignores_filename_and_external_decrypt_is_atomic(inputs, tmp_path, monkeypatch):
    root, base, licenses, tool = inputs
    rap = bytes(range(16))
    (licenses/'arbitrary.rap').write_bytes(rap)
    encrypted = edat(rap)
    dlc = make_pkg(tmp_path/'dlc.pkg', [('USRDIR/data/dlc/a.edat', encrypted)], content_id=DLC)
    calls = []
    def run(command, **kwargs):
        calls.append(command)
        if setup.os.name == 'nt':
            assert kwargs['creationflags'] == setup.subprocess.CREATE_NO_WINDOW
        exe, _, _, source = command
        assert (Path(exe).parent/'dev_hdd0/home/00000001/exdata'/f'{DLC}.rap').read_bytes() == rap
        Path(source + '.unedat').write_bytes(b'decrypted')
        return type('Completed', (), {'returncode': 0})()
    monkeypatch.setattr(setup.subprocess, 'run', run)
    setup.prepare(root, [base, dlc], licenses, tool)
    assert len(calls) == 1
    assert (root/'mounted/USRDIR/data/dlc/a.edat').read_bytes() == b'decrypted'
    assert (root/'packages'/DLC/'content/USRDIR/data/dlc/a.edat').read_bytes() == encrypted
    assert not (tool.parent/'dev_hdd0').exists()


def test_decrypt_failure_rolls_back_mount_and_preserves_saves(inputs, tmp_path, monkeypatch):
    root, base, licenses, tool = inputs
    setup.prepare(root, [base], licenses, tool)
    (root/'savedata/slot').write_bytes(b'save')
    (licenses/'x.rap').write_bytes(bytes(16))
    dlc = make_pkg(tmp_path/'dlc.pkg', [('USRDIR/data/dlc/a.edat', edat(bytes(16)))], content_id=DLC)
    monkeypatch.setattr(setup.subprocess, 'run', lambda *a, **k: type('Done', (), {'returncode': 1})())
    with pytest.raises(setup.SetupError, match='RPCS3'):
        setup.prepare(root, [dlc], licenses, tool)
    assert (root/'mounted/EBOOT.ELF').read_bytes() == ELF
    assert not (root/'mounted/USRDIR/data/dlc/a.edat').exists()
    assert (root/'savedata/slot').read_bytes() == b'save'
    assert not list(root.glob('.prepare-*'))


def test_invalid_elf_does_not_replace_mount(inputs, monkeypatch):
    root, base, licenses, tool = inputs
    monkeypatch.setattr(setup, 'decrypt_self', lambda *args: b'bad')
    with pytest.raises(setup.SetupError, match='ELF'):
        setup.prepare(root, [base], licenses, tool)
    assert not (root/'mounted').exists()


def test_other_valid_ppu_elf_version_keeps_previous_mount(inputs, monkeypatch):
    root, base, licenses, tool = inputs
    setup.prepare(root, [base], licenses, tool)
    old_marker = root/'mounted/.lajungla-setup.json'
    old_marker.unlink()  # Force preparation through the decoder again.
    other_version = ELF + b'different game revision'
    monkeypatch.setattr(setup, 'decrypt_self', lambda *args: other_version)
    with pytest.raises(setup.SetupError, match='not the Tokyo Jungle version'):
        setup.prepare(root, [], licenses, tool)
    assert (root/'mounted/EBOOT.ELF').read_bytes() == ELF


def test_symlink_mount_rejected(inputs, tmp_path):
    root, base, licenses, tool = inputs
    root.mkdir()
    outside = tmp_path/'outside'
    outside.mkdir()
    try:
        (root/'mounted').symlink_to(outside, target_is_directory=True)
    except OSError:
        # Directory junctions need no Windows developer mode/admin rights.
        result = setup.subprocess.run(['cmd', '/c', 'mklink', '/J', str(root/'mounted'), str(outside)],
                                      capture_output=True)
        assert result.returncode == 0
    try:
        with pytest.raises(setup.SetupError, match='Links and reparse points'):
            setup.prepare(root, [base], licenses, tool)
        assert not list(outside.iterdir())
    finally:
        (root/'mounted').rmdir()


def test_empty_import_reuses_installed_manifests_and_exports_elf(inputs, tmp_path):
    root, base, licenses, tool = inputs
    setup.prepare(root, [base], licenses, tool)
    export = tmp_path/'output/EBOOT.ELF'
    setup.prepare(root, [], licenses, tool, export)
    assert export.read_bytes() == ELF
    assert (export.parent/'PARAM.SFO').read_bytes() == b'synthetic-sfo'
    assert not setup.prepare(root, [], licenses, tool, export)['changed']


def test_publication_failure_restores_previous_mount_and_elf(inputs, tmp_path, monkeypatch):
    root, base, licenses, tool = inputs
    export = tmp_path/'EBOOT.ELF'
    setup.prepare(root, [base], licenses, tool, export)
    export.write_bytes(b'previous export')
    (export.parent/'PARAM.SFO').write_bytes(b'previous sfo')
    dlc = make_pkg(tmp_path/'dlc.pkg', [('USRDIR/data/dlc/animal', b'animal')], content_id=DLC)
    replace = setup.os.replace
    def fail_stage(source, target):
        if Path(source).name == 'mounted' and Path(source).parent.name.startswith('.prepare-'):
            raise OSError('synthetic publication failure')
        return replace(source, target)
    monkeypatch.setattr(setup.os, 'replace', fail_stage)
    with pytest.raises(setup.SetupError, match='publication failure'):
        setup.prepare(root, [dlc], licenses, tool, export)
    assert export.read_bytes() == b'previous export'
    assert (export.parent/'PARAM.SFO').read_bytes() == b'previous sfo'
    assert (root/'mounted/EBOOT.ELF').read_bytes() == ELF
    assert not (root/'mounted/USRDIR/data/dlc/animal').exists()


def test_missing_license_rolls_back_before_external_tool(inputs, tmp_path, monkeypatch):
    root, base, licenses, tool = inputs
    setup.prepare(root, [base], licenses, tool)
    dlc = make_pkg(tmp_path/'dlc.pkg', [('USRDIR/data/dlc/a.edat', edat(bytes(16)))], content_id=DLC)
    def forbidden(*args, **kwargs):
        pytest.fail('RPCS3 must not run without authenticated license')
    monkeypatch.setattr(setup.subprocess, 'run', forbidden)
    with pytest.raises(setup.SetupError, match='No valid RAP license'):
        setup.prepare(root, [dlc], licenses, tool)
    assert (root/'mounted/EBOOT.ELF').read_bytes() == ELF


def test_modified_original_refused_on_noop(inputs):
    root, base, licenses, tool = inputs
    setup.prepare(root, [base], licenses, tool)
    (root/'packages'/BASE/'content/USRDIR/data/base').write_bytes(b'tampered')
    with pytest.raises(setup.SetupError, match='was modified'):
        setup.prepare(root, [], licenses, tool)
    assert (root/'mounted/USRDIR/data/base').read_bytes() == b'base'


def test_reparse_point_mount_rejected_without_admin(inputs, tmp_path):
    root, base, licenses, tool = inputs
    root.mkdir()
    outside = tmp_path/'outside'
    outside.mkdir()
    command = ['cmd', '/c', 'mklink', '/J', str(root/'mounted'), str(outside)]
    result = setup.subprocess.run(command, capture_output=True)
    assert result.returncode == 0
    try:
        with pytest.raises(setup.SetupError, match='Links and reparse points'):
            setup.prepare(root, [base], licenses, tool)
        assert not list(outside.iterdir())
    finally:
        (root/'mounted').rmdir()  # Remove the junction itself, never its target.


def test_conflicting_setup_lock_refuses_changes(inputs):
    root, base, licenses, tool = inputs
    root.mkdir()
    (root/'.setup.lock').write_text('another process')
    with pytest.raises(setup.SetupError, match='already running'):
        setup.prepare(root, [base], licenses, tool)
    assert not (root/'packages').exists()


def test_cli_reports_error_without_secret_values(inputs, capsys):
    root, base, licenses, tool = inputs
    with pytest.raises(SystemExit) as error:
        setup.main(['--root', str(root), '--licenses', str(licenses), '--rpcs3', str(tool)])
    assert error.value.code == 1
    assert 'base game package' in capsys.readouterr().err


def test_cli_optional_license_folder_and_success(inputs, capsys):
    root, base, _, tool = inputs
    assert setup.main(['--root', str(root), '--package', str(base), '--rpcs3', str(tool)]) == 0
    assert (root/'licenses').is_dir()
    assert 'Content prepared.' in capsys.readouterr().out


def test_wrong_license_authentication_never_calls_tool(inputs, tmp_path, monkeypatch):
    root, base, licenses, tool = inputs
    (licenses/'wrong-name.rap').write_bytes(bytes(16))
    dlc = make_pkg(tmp_path/'finished.pkg.crdownload',
                   [('USRDIR/data/dlc/a.edat', edat(bytes(range(16))))], content_id=DLC)
    monkeypatch.setattr(setup.subprocess, 'run', lambda *a, **kw: pytest.fail('unauthenticated EDAT'))
    with pytest.raises(setup.SetupError, match='No valid RAP license'):
        setup.prepare(root, [base, dlc], licenses, tool)
    assert not (root/'mounted').exists()
    assert (root/'packages'/DLC/'content/USRDIR/data/dlc/a.edat').exists()


def test_trophy_conversion_failure_keeps_previous_mount_and_save(inputs, tmp_path, monkeypatch):
    import lajungla_trophy_catalog as converter
    root, base, licenses, tool = inputs
    package = make_pkg(tmp_path/'with-trophies.pkg', [
        ('USRDIR/EBOOT.BIN', b'synthetic-self'),
        ('TROPDIR/NPWR01344_00/TROPHY.TRP', b'fixture')], content_id=BASE)
    def convert(source, output, language):
        output.mkdir(parents=True)
        (output/'catalog.bin').write_bytes(bytes([language]))
    monkeypatch.setattr(setup, 'prepare_catalog', convert)
    setup.prepare(root, [package], licenses, tool)
    (root/'savedata'/'slot').write_bytes(b'preserve progress')
    mounted = root/'mounted'
    marker = (mounted/'.lajungla-setup.json').read_bytes()
    # Broken disposable output forces regeneration, whose conversion then fails.
    (mounted/'.lajungla/trophies/es/catalog.bin').write_bytes(b'damaged metadata')
    def fail(*args, **kwargs):
        raise converter.CatalogError('invalid trophy archive')
    monkeypatch.setattr(setup, 'prepare_catalog', fail)
    with pytest.raises(setup.SetupError, match='invalid trophy archive'):
        setup.prepare(root, [], licenses, tool)
    assert (mounted/'.lajungla-setup.json').read_bytes() == marker
    assert (mounted/'EBOOT.ELF').read_bytes() == ELF
    assert (root/'savedata'/'slot').read_bytes() == b'preserve progress'


def test_package_cannot_replace_private_generated_metadata(inputs, tmp_path):
    root, _, licenses, tool = inputs
    package = make_pkg(tmp_path/'reserved.pkg', [('USRDIR/EBOOT.BIN', b'synthetic-self'),
                       ('.lajungla/trophies/es/catalog.bin', b'untrusted')], content_id=BASE)
    with pytest.raises(setup.SetupError, match='reserved for preparation'):
        setup.prepare(root, [package], licenses, tool)
    assert not (root/'mounted').exists()


# --- v1.01: game update packages ---------------------------------------------

def make_sfo(**strings):
    """A minimal PARAM.SFO holding only string entries."""
    keys, values, index = b'', b'', b''
    for key, value in sorted(strings.items()):
        raw = value.encode() + b'\0'
        index += struct.pack('<HHIII', len(keys), 0x0204, len(raw), len(raw), len(values))
        keys += key.encode() + b'\0'
        values += raw
    key_table = 20 + len(index)
    return b'\0PSF' + struct.pack('<IIII', 0x101, key_table, key_table + len(keys), len(strings)) + index + keys + values


@pytest.fixture
def versioned(tmp_path, monkeypatch):
    base = make_pkg(tmp_path/'base.pkg', [
        ('USRDIR/EBOOT.BIN', b'self-1.00'), ('USRDIR/data/base', b'base'),
        ('PARAM.SFO', make_sfo(APP_VER='01.00', VERSION='01.00'))], content_id=BASE)
    update = make_pkg(tmp_path/'update.pkg', [
        ('USRDIR/EBOOT.BIN', b'self-1.01'), ('USRDIR/data/lang/new.bin', b'added'),
        ('PARAM.SFO', make_sfo(APP_VER='01.01', VERSION='01.00'))], content_id=BASE)
    licenses = tmp_path/'licenses'
    licenses.mkdir()
    tool = tmp_path/'tool'/'rpcs3.exe'
    tool.parent.mkdir()
    tool.write_bytes(b'never executed')
    old = ELF + b'1.00'
    new = ELF + b'1.01'
    monkeypatch.setattr(setup, 'decrypt_self', lambda data, key=None: new if data == b'self-1.01' else old)
    monkeypatch.setattr(setup, 'EXPECTED_ELF_SHA256', hashlib.sha256(new).hexdigest())
    monkeypatch.setattr(setup, 'BASE_ELF_SHA256', hashlib.sha256(old).hexdigest())
    return tmp_path/'game', base, update, licenses, tool, new


def test_update_package_is_stored_beside_the_base_and_laid_over_it(versioned):
    root, base, update, licenses, tool, new = versioned
    assert setup.prepare(root, [update, base], licenses, tool)['package_count'] == 2
    assert sorted(path.name for path in (root/'packages').iterdir()) == [BASE, BASE + '-A0101']
    assert (root/'packages'/BASE/'content/USRDIR/EBOOT.BIN').read_bytes() == b'self-1.00'
    mounted = root/'mounted'
    assert (mounted/'USRDIR/EBOOT.BIN').read_bytes() == b'self-1.01'
    assert (mounted/'EBOOT.ELF').read_bytes() == new
    assert (mounted/'USRDIR/data/base').read_bytes() == b'base'
    assert (mounted/'USRDIR/data/lang/new.bin').read_bytes() == b'added'
    assert setup.sfo_strings((mounted/'PARAM.SFO').read_bytes())['APP_VER'] == '01.01'
    assert setup.prepare(root, [], licenses, tool)['changed'] is False


def test_base_alone_names_the_missing_update(versioned):
    root, base, update, licenses, tool, new = versioned
    with pytest.raises(setup.SetupError, match='v1.01 update package'):
        setup.prepare(root, [base], licenses, tool)
    assert not (root/'mounted').exists()
    assert setup.prepare(root, [update], licenses, tool)['changed'] is True


def test_update_alone_is_not_a_game(versioned):
    root, base, update, licenses, tool, new = versioned
    with pytest.raises(setup.SetupError, match='base game package'):
        setup.prepare(root, [update], licenses, tool)


def test_update_with_extra_code_is_refused(versioned, tmp_path):
    root, base, update, licenses, tool, new = versioned
    bad = make_pkg(tmp_path/'bad.pkg', [
        ('USRDIR/EBOOT.BIN', b'self-1.01'), ('USRDIR/extra.sprx', b'SCE\0module'),
        ('PARAM.SFO', make_sfo(APP_VER='01.01', VERSION='01.00'))], content_id=BASE)
    with pytest.raises(setup.SetupError, match='besides EBOOT.BIN'):
        setup.prepare(root, [base, bad], licenses, tool)
    assert not (root/'mounted').exists()


def test_dlc_still_mounts_over_an_updated_game(versioned, tmp_path):
    root, base, update, licenses, tool, new = versioned
    dlc = make_pkg(tmp_path/'dlc.pkg', [('USRDIR/data/dlc/animal', b'animal'),
                                        ('PARAM.SFO', make_sfo(VERSION='01.00'))], content_id=DLC)
    setup.prepare(root, [base, update, dlc], licenses, tool)
    assert (root/'mounted/USRDIR/data/dlc/animal').read_bytes() == b'animal'
    assert (root/'mounted/USRDIR/EBOOT.BIN').read_bytes() == b'self-1.01'


def test_unsupported_self_revision_falls_back_to_rpcs3_per_license(versioned, monkeypatch):
    root, base, update, licenses, tool, new = versioned
    (licenses/'sub').mkdir()
    (licenses/'wrong.rap').write_bytes(bytes(16))
    (licenses/'sub'/'right.rap').write_bytes(bytes(range(16)))
    content_id = 'UP9000-NPUA80523_00-BASEFIXTURE00000'
    data = b'SCE\0' + bytes(60) + b'NPD\0' + bytes(12) + content_id.encode() + bytes(64)

    def refuse(payload, key=None):
        raise setup.UnsupportedSelf('0x1c')
    monkeypatch.setattr(setup, 'decrypt_self', refuse)
    seen = []

    def run(command, cwd, **kwargs):
        rap = (Path(cwd)/'dev_hdd0/home/00000001/exdata'/f'{content_id}.rap').read_bytes()
        seen.append(rap)
        if rap == bytes(range(16)):
            Path(command[-1]).with_name('EBOOT.elf').write_bytes(new)
        return type('Done', (), {'returncode': 0})()
    monkeypatch.setattr(setup.subprocess, 'run', run)
    work = root/'work'
    work.mkdir(parents=True)
    raps = setup._licenses(licenses)
    assert raps == [bytes(16), bytes(range(16))]  # found below the folder too
    assert setup._elf(data, raps, tool, work) == new
    assert seen == raps  # the wrong license is tried and produces nothing
    assert setup._elf(data, list(reversed(raps)), tool, work) == new
    assert seen[2:] == [bytes(range(16))]
    assert not (work/'rpcs3/dev_hdd0/home/00000001/exdata'/f'{content_id}.rap').exists()
    with pytest.raises(setup.SetupError, match='valid ELF'):
        setup._elf(data, [bytes(16)], tool, work)


def test_rpcs3_decrypts_the_executable_and_then_the_edats_in_one_preparation(versioned, tmp_path, monkeypatch):
    """The whole v1.01 path: RPCS3 for EBOOT.BIN, then RPCS3 again for each EDAT.

    Both steps share one private RPCS3 profile, and RPCS3 makes its own profile
    folders, so the second step must accept that they are already there.
    """
    root, base, update, licenses, tool, new = versioned
    game_rap, dlc_rap = bytes(range(16)), bytes(range(16, 32))
    (licenses/'game.rap').write_bytes(game_rap)
    (licenses/'dlc.rap').write_bytes(dlc_rap)
    self_file = b'SCE\0' + bytes(60) + b'NPD\0' + bytes(12) + BASE.encode() + bytes(64)
    update = make_pkg(tmp_path/'update-self.pkg', [
        ('USRDIR/EBOOT.BIN', self_file),
        ('PARAM.SFO', make_sfo(APP_VER='01.01', VERSION='01.00'))], content_id=BASE)
    encrypted = edat(dlc_rap)
    dlc = make_pkg(tmp_path/'dlc.pkg', [('USRDIR/data/dlc/a.edat', encrypted),
                                        ('PARAM.SFO', make_sfo(VERSION='01.00'))], content_id=DLC)

    def refuse(payload, key=None):
        raise setup.UnsupportedSelf('0x1c')
    monkeypatch.setattr(setup, 'decrypt_self', refuse)
    decrypted = []

    def run(command, cwd, **kwargs):
        exdata = Path(cwd)/'dev_hdd0/home/00000001/exdata'
        exdata.mkdir(parents=True, exist_ok=True)  # RPCS3 does this on every start
        source = Path(command[-1])
        decrypted.append(source.name)
        if source.name == 'EBOOT.BIN':
            if (exdata/f'{BASE}.rap').read_bytes() == game_rap:
                source.with_name('EBOOT.elf').write_bytes(new)
        else:
            assert (exdata/f'{DLC}.rap').read_bytes() == dlc_rap
            assert not (exdata/f'{BASE}.rap').exists()
            source.with_name(source.name + '.unedat').write_bytes(b'decrypted')
        return type('Done', (), {'returncode': 0})()
    monkeypatch.setattr(setup.subprocess, 'run', run)
    assert setup.prepare(root, [base, update, dlc], licenses, tool)['changed'] is True
    assert decrypted.count('a.edat') == 1 and decrypted[-1] == 'a.edat'
    assert (root/'mounted/EBOOT.ELF').read_bytes() == new
    assert (root/'mounted/USRDIR/data/dlc/a.edat').read_bytes() == b'decrypted'
    assert not list(root.glob('.prepare-*'))
