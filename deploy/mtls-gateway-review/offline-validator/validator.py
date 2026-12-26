"""Pure in-memory prototype; no I/O, network, private keys or deployment.

Requires the already available cryptography verifier. No project dependency
or runtime permission is added. Trust pins, time and previous generation floor
must come from independent owner-reviewed state, not the candidate.
"""
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import hashlib
import re

from cryptography import x509
from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm, InternalError
from cryptography.hazmat.primitives import serialization, hashes
from cryptography.hazmat.primitives.asymmetric import rsa, ec
from cryptography.x509.verification import PolicyBuilder, Store, VerificationError

MAX_CERT = 32 * 1024
MAX_CRL = 128 * 1024
MAX_CHAIN = 4
MAX_REVOKED = 256
MAX_ALLOWED = 16
MIN_REMAINING = timedelta(hours=24)
MAX_CRL_LIFE = timedelta(days=31)
MAX_GENERATION = (1 << 63) - 1
MAX_SERIAL = (1 << 159) - 1


class Refused(ValueError):
    """Fixed diagnostic only; no certificate, serial, name or input echo."""


def require(condition, code):
    if not condition: raise Refused(code)


@dataclass(frozen=True)
class Trust:
    fqdn: str = field(repr=False)
    server_root_der: bytes = field(repr=False)
    server_root_sha256: str = field(repr=False)
    client_ca_der: bytes = field(repr=False)
    client_ca_sha256: str = field(repr=False)


@dataclass(frozen=True)
class Candidate:
    generation: int
    server_leaf_der: bytes = field(repr=False)
    server_intermediates_der: tuple[bytes, ...] = field(repr=False)
    client_crl_der: bytes = field(repr=False)
    allowed_serials: tuple[int, ...] = field(repr=False)


@dataclass(frozen=True)
class Floor:
    generation: int
    bundle_sha256: str = field(repr=False)
    crl_number: int = field(repr=False)
    crl_sha256: str = field(repr=False)
    crl_issued_at: datetime = field(repr=False)
    revoked_serials: tuple[int, ...] = field(repr=False)
    allowed_serials: tuple[int, ...] = field(repr=False)
    trust_sha256: str = field(repr=False)


@dataclass(frozen=True)
class Validation:
    status: str
    generation: int
    allowlisted_count: int
    revoked_count: int
    next_floor: Floor = field(repr=False)


def sha(raw): return hashlib.sha256(raw).hexdigest()


def exact_digest(value):
    return type(value) is str and re.fullmatch(r"[a-f0-9]{64}",value) is not None


def fqdn_valid(value):
    require(type(value) is str and value.isascii() and len(value)<=253,"NAME")
    labels=value.split(".")
    require(len(labels)>=3 and all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?",label)
        and not label.startswith("xn--") for label in labels)
        and re.fullmatch(r"[a-z]{2,63}",labels[-1])
        and labels[-1] not in {"localhost","local","test","example","invalid","onion","internal","arpa"}
        and "localhost" not in labels,"NAME")
    return value


def bounded_serials(value, limit, *, nonempty=False):
    require(type(value) is tuple and len(value)<=limit and (not nonempty or value),"SERIALS")
    require(all(type(n) is int and 1<=n<=MAX_SERIAL for n in value),"SERIALS")
    require(value==tuple(sorted(set(value))),"SERIALS")
    return value


def bounded_integer(value, *, minimum=1):
    return type(value) is int and minimum<=value<=MAX_GENERATION


def cert(raw):
    require(type(raw) is bytes and 0<len(raw)<=MAX_CERT,"CERT_SIZE")
    obj=x509.load_der_x509_certificate(raw)
    require(obj.public_bytes(serialization.Encoding.DER)==raw,"CERT_DER")
    return obj


def crl_object(raw):
    require(type(raw) is bytes and 0<len(raw)<=MAX_CRL,"CRL_SIZE")
    obj=x509.load_der_x509_crl(raw)
    require(obj.public_bytes(serialization.Encoding.DER)==raw,"CRL_DER")
    return obj


def digest_parts(*parts):
    h=hashlib.sha256(b"K01-OFFLINE-TLS-CANDIDATE-v1\0")
    for raw in parts:
        h.update(len(raw).to_bytes(4,"big"));h.update(raw)
    return h.hexdigest()


def ints(values):
    return b"".join(n.to_bytes(20,"big") for n in values)


def whole_utc(value):
    return type(value) is datetime and value.tzinfo is timezone.utc and value.microsecond==0


def valid_time(value):
    require(whole_utc(value) and 2020<=value.year<=2100,"CLOCK")


def current_cert(obj,now):
    require(obj.not_valid_before_utc<=now and obj.not_valid_after_utc-now>=MIN_REMAINING,
            "CERT_TIME")


def strong_key(obj):
    key=obj.public_key()
    require((isinstance(key,rsa.RSAPublicKey) and 2048<=key.key_size<=4096) or
            (isinstance(key,ec.EllipticCurvePublicKey) and key.curve.name in {"secp256r1","secp384r1","secp521r1"}),
            "KEY_STRENGTH")


def strong_signature(obj):
    alg=obj.signature_hash_algorithm
    # Restrict prototype to supported SHA-2 hashes and RSA/P-curve keys.
    require(alg is not None and alg.name in {"sha256","sha384","sha512"},"SIGNATURE_ALGORITHM")


def root_ca(raw,pin,now,*,crl_sign=False):
    require(exact_digest(pin) and type(raw) is bytes and sha(raw)==pin,"TRUST_PIN")
    obj=cert(raw);current_cert(obj,now);strong_signature(obj);strong_key(obj)
    basic=obj.extensions.get_extension_for_class(x509.BasicConstraints)
    usage=obj.extensions.get_extension_for_class(x509.KeyUsage)
    require(obj.subject==obj.issuer and basic.critical and basic.value.ca and usage.critical
            and usage.value.key_cert_sign and (not crl_sign or (usage.value.crl_sign and basic.value.path_length==0)),"TRUST_CA")
    obj.verify_directly_issued_by(obj)
    return obj


def inspect_crl(raw,ca,now):
    obj=crl_object(raw);strong_signature(obj)
    require(obj.issuer==ca.subject and obj.is_signature_valid(ca.public_key()),"CRL_ISSUER")
    number=obj.extensions.get_extension_for_class(x509.CRLNumber)
    aki=obj.extensions.get_extension_for_class(x509.AuthorityKeyIdentifier)
    ski=ca.extensions.get_extension_for_class(x509.SubjectKeyIdentifier).value.digest
    require(not number.critical and not aki.critical and aki.value.key_identifier==ski
            and aki.value.authority_cert_issuer is None and aki.value.authority_cert_serial_number is None,
            "CRL_EXTENSIONS")
    require({e.oid for e in obj.extensions}=={number.oid,aki.oid},"CRL_EXTENSIONS")
    require(bounded_integer(number.value.crl_number),"CRL_NUMBER")
    issued=obj.last_update_utc
    require(whole_utc(issued) and whole_utc(obj.next_update_utc) and issued<=now
            and obj.next_update_utc-now>=MIN_REMAINING
            and timedelta(0)<obj.next_update_utc-issued<=MAX_CRL_LIFE,"CRL_TIME")
    require(len(obj)<=MAX_REVOKED,"CRL_COUNT")
    revoked=[]
    for entry in obj:
        require(whole_utc(entry.revocation_date_utc) and entry.revocation_date_utc<=issued
                and 1<=entry.serial_number<=MAX_SERIAL,"CRL_ENTRY")
        for ext in entry.extensions:
            require(not ext.critical and isinstance(ext.value,(x509.CRLReason,x509.InvalidityDate)),
                    "CRL_ENTRY_EXTENSION")
            if isinstance(ext.value,x509.CRLReason):
                require(ext.value.reason!=x509.ReasonFlags.remove_from_crl,"CRL_ENTRY_EXTENSION")
            if isinstance(ext.value,x509.InvalidityDate):
                require(whole_utc(ext.value.invalidity_date_utc) and
                        ext.value.invalidity_date_utc<=entry.revocation_date_utc,"CRL_ENTRY_EXTENSION")
        revoked.append(entry.serial_number)
    require(len(revoked)==len(set(revoked)),"CRL_DUPLICATE")
    return number.value.crl_number,issued,tuple(sorted(revoked))


def _validate(candidate,trust,previous,now,bootstrap_confirmed):
    require(type(candidate) is Candidate and type(trust) is Trust,"INPUT")
    require(type(bootstrap_confirmed) is bool,"BOOTSTRAP")
    valid_time(now);name=fqdn_valid(trust.fqdn)
    require(bounded_integer(candidate.generation),"GENERATION")
    bounded_serials(candidate.allowed_serials,MAX_ALLOWED,nonempty=True)
    require(trust.server_root_sha256!=trust.client_ca_sha256,"TRUST_SEPARATION")
    # Bound size before hash, parse or constructing a verification store.
    for raw in (trust.server_root_der,trust.client_ca_der):
        require(type(raw) is bytes and 0<len(raw)<=MAX_CERT,"CERT_SIZE")
    server_ca=root_ca(trust.server_root_der,trust.server_root_sha256,now)
    client_ca=root_ca(trust.client_ca_der,trust.client_ca_sha256,now,crl_sign=True)
    require(server_ca.public_key().public_bytes(serialization.Encoding.DER,
            serialization.PublicFormat.SubjectPublicKeyInfo)!=client_ca.public_key().public_bytes(
            serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo),"TRUST_SEPARATION")
    trust_digest=digest_parts(name.encode(),trust.server_root_sha256.encode(),trust.client_ca_sha256.encode())
    require(type(candidate.server_intermediates_der) is tuple
            and len(candidate.server_intermediates_der)<=MAX_CHAIN,"CHAIN_SIZE")
    leaf=cert(candidate.server_leaf_der)
    intermediates=[cert(raw) for raw in candidate.server_intermediates_der]
    all_certs=[leaf,*intermediates,server_ca]
    require(len({c.fingerprint(hashes.SHA256())
                 for c in all_certs})==len(all_certs),"CHAIN_DUPLICATE")
    for c in all_certs:current_cert(c,now);strong_signature(c);strong_key(c)
    san=leaf.extensions.get_extension_for_class(x509.SubjectAlternativeName)
    require(list(san.value)==[x509.DNSName(name)],"SERVER_SAN")
    verifier=PolicyBuilder().store(Store([server_ca])).time(now).max_chain_depth(MAX_CHAIN).build_server_verifier(x509.DNSName(name))
    verified=verifier.verify(leaf,intermediates)
    require(verified==all_certs,"CHAIN_ORDER")
    number,issued,revoked=inspect_crl(candidate.client_crl_der,client_ca,now)
    require(not set(candidate.allowed_serials)&set(revoked),"DEVICE_REVOKED")
    crl_digest=sha(candidate.client_crl_der)
    bundle_digest=digest_parts(trust_digest.encode(),candidate.generation.to_bytes(8,"big"),
            candidate.server_leaf_der,len(intermediates).to_bytes(1,"big"),
            *candidate.server_intermediates_der,candidate.client_crl_der,ints(candidate.allowed_serials))
    floor=Floor(candidate.generation,bundle_digest,number,crl_digest,issued,revoked,candidate.allowed_serials,trust_digest)
    status="validated_candidate"
    if previous is None:
        require(bootstrap_confirmed and candidate.generation==1,"BOOTSTRAP")
    else:
        require(not bootstrap_confirmed and type(previous) is Floor and
                bounded_integer(previous.generation) and bounded_integer(previous.crl_number) and
                whole_utc(previous.crl_issued_at) and previous.crl_issued_at<=now and
                all(exact_digest(v) for v in (previous.bundle_sha256,previous.crl_sha256,previous.trust_sha256))
                and previous.trust_sha256==trust_digest,"FLOOR")
        bounded_serials(previous.revoked_serials,MAX_REVOKED)
        bounded_serials(previous.allowed_serials,MAX_ALLOWED,nonempty=True)
        require(not set(previous.revoked_serials)&set(previous.allowed_serials),"FLOOR")
        if candidate.generation==previous.generation:
            require(floor==previous,"GENERATION_CONFLICT");status="identical_replay"
        else:
            require(previous.generation<MAX_GENERATION and candidate.generation==previous.generation+1,"GENERATION_ORDER")
            require(number>=previous.crl_number,"CRL_ROLLBACK")
            require(issued>=previous.crl_issued_at,"CRL_ISSUANCE_ROLLBACK")
            if number==previous.crl_number:
                require(crl_digest==previous.crl_sha256 and issued==previous.crl_issued_at and
                        revoked==previous.revoked_serials,"CRL_CONFLICT")
            require(set(previous.revoked_serials)<=set(revoked),"CRL_REVOCATION_ROLLBACK")
            require(set(previous.allowed_serials)-set(candidate.allowed_serials)<=set(revoked),"DEVICE_REMOVAL_UNREVOKED")
    return Validation(status,candidate.generation,len(candidate.allowed_serials),len(revoked),floor)


def validate(candidate,trust,previous,now,*,bootstrap_confirmed=False):
    """Returns redacted status/counts and next_floor (not included in repr).
    No files, keys, state mutation or publication. Caller's trusted time and
    stored prior floor must be supplied explicitly; intentional bootstrap only.
    All refusals have fixed diagnostic strings.
    """
    try:return _validate(candidate,trust,previous,now,bootstrap_confirmed)
    except Refused:raise
    except (ValueError,TypeError,AttributeError,OverflowError,InvalidSignature,
            UnsupportedAlgorithm,InternalError,VerificationError,x509.ExtensionNotFound,x509.DuplicateExtension,
            x509.InvalidVersion,x509.UnsupportedGeneralNameType):
        raise Refused("CERT_OR_CRL_INVALID") from None
