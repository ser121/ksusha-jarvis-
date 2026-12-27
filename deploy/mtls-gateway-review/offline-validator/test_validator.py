"""Public certificate/CRL fixtures minted only in process, no files/sockets."""
from dataclasses import replace
from datetime import datetime,timedelta,timezone
import unittest
from cryptography import x509
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID,ExtendedKeyUsageOID,ExtensionOID
from validator import Candidate,Trust,Refused,validate,sha

NOW=datetime(2026,12,27,0,0,tzinfo=timezone.utc)
NAME="preview.synthetic.net"
DER=serialization.Encoding.DER


def key():return rsa.generate_private_key(public_exponent=65537,key_size=2048)
def dn(s):return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,s)])
def usage(ca):
    return x509.KeyUsage(digital_signature=not ca,content_commitment=False,key_encipherment=not ca,
        data_encipherment=False,key_agreement=False,key_cert_sign=ca,crl_sign=ca,
        encipher_only=None,decipher_only=None)


def ca(label,private,*,path_length=0):
    name=dn(label);pub=private.public_key()
    return (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(pub).serial_number(100)
        .not_valid_before(NOW-timedelta(days=1)).not_valid_after(NOW+timedelta(days=100))
        .add_extension(x509.BasicConstraints(ca=True,path_length=path_length),critical=True)
        .add_extension(usage(True),critical=True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(pub),critical=False)
        .sign(private,hashes.SHA256()))


def leaf(private,issuer,issuer_key,*,sans=None,serial=1,remaining=timedelta(days=7),before=None,eku=None):
    if sans is None:sans=[x509.DNSName(NAME)]
    pub=private.public_key()
    return (x509.CertificateBuilder().subject_name(dn("synthetic leaf")).issuer_name(issuer.subject)
        .public_key(pub).serial_number(serial).not_valid_before(before or NOW-timedelta(days=1))
        .not_valid_after(NOW+remaining)
        .add_extension(x509.BasicConstraints(ca=False,path_length=None),critical=True)
        .add_extension(usage(False),critical=True)
        .add_extension(x509.SubjectAlternativeName(sans),critical=False)
        .add_extension(x509.ExtendedKeyUsage(eku or [ExtendedKeyUsageOID.SERVER_AUTH]),critical=False)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(pub),critical=False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(issuer_key.public_key()),critical=False)
        .sign(issuer_key,hashes.SHA256()).public_bytes(DER))


def crl(issuer,private,*,number=1,serials=(),remaining=timedelta(days=7),last=None,reason=None,delta=False,
        revocation_date=None,invalidity_date=None):
    issued=last or NOW-timedelta(hours=1)
    builder=(x509.CertificateRevocationListBuilder().issuer_name(issuer.subject)
        .last_update(issued).next_update(NOW+remaining)
        .add_extension(x509.CRLNumber(number),critical=False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(private.public_key()),critical=False))
    if delta:builder=builder.add_extension(x509.DeltaCRLIndicator(1),critical=True)
    for serial in serials:
        entry=x509.RevokedCertificateBuilder().serial_number(serial).revocation_date(revocation_date or issued-timedelta(minutes=1))
        if reason is not None:entry=entry.add_extension(x509.CRLReason(reason),critical=False)
        if invalidity_date is not None:entry=entry.add_extension(x509.InvalidityDate(invalidity_date),critical=False)
        builder=builder.add_revoked_certificate(entry.build())
    return builder.sign(private,hashes.SHA256()).public_bytes(DER)


class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server_key=key();cls.client_key=key();cls.foreign_key=key();cls.leaf_key=key()
        cls.server=ca("synthetic server",cls.server_key,path_length=2)
        cls.client=ca("synthetic client",cls.client_key)
        cls.foreign=ca("synthetic foreign",cls.foreign_key)
        server=cls.server.public_bytes(DER);client=cls.client.public_bytes(DER)
        cls.trust=Trust(NAME,server,sha(server),client,sha(client))
        cls.good=Candidate(1,leaf(cls.leaf_key,cls.server,cls.server_key),(),
                           crl(cls.client,cls.client_key),(7,))

    def initial(self):
        return validate(self.good,self.trust,None,NOW,bootstrap_confirmed=True)

    def test_bootstrap_and_identical_replay(self):
        first=self.initial()
        self.assertEqual((first.status,first.generation,first.revoked_count,first.allowlisted_count),
                         ("validated_candidate",1,0,1))
        self.assertNotIn(NAME,repr(first));self.assertNotIn(first.next_floor.bundle_sha256,repr(first))
        replay=validate(self.good,self.trust,first.next_floor,NOW)
        self.assertEqual(replay.status,"identical_replay");self.assertEqual(replay.next_floor,first.next_floor)
        with self.assertRaises(Refused):validate(self.good,self.trust,None,NOW)
        with self.assertRaises(Refused):validate(self.good,self.trust,first.next_floor,NOW,bootstrap_confirmed=True)
        self.assertRaises(Refused,validate,replace(self.good,generation=2),self.trust,None,NOW,bootstrap_confirmed=True)

    def test_server_renewal_same_verified_crl(self):
        first=self.initial();next_=replace(self.good,generation=2,server_leaf_der=leaf(
            self.leaf_key,self.server,self.server_key,serial=2))
        result=validate(next_,self.trust,first.next_floor,NOW)
        self.assertEqual(result.status,"validated_candidate")
        self.assertEqual(result.next_floor.crl_sha256,first.next_floor.crl_sha256)
        self.assertNotEqual(result.next_floor.bundle_sha256,first.next_floor.bundle_sha256)

    def test_revocation_and_monotonic_floor(self):
        first=self.initial().next_floor
        revoked=replace(self.good,generation=2,client_crl_der=crl(self.client,self.client_key,number=2,serials=(7,)),
                        allowed_serials=(8,))
        second=validate(revoked,self.trust,first,NOW).next_floor
        self.assertEqual(second.revoked_serials,(7,))
        bad=[replace(revoked,allowed_serials=(7,)),replace(self.good,generation=3),
             replace(revoked,generation=3,client_crl_der=crl(self.client,self.client_key,number=2,serials=(9,))),
             replace(revoked,generation=3,client_crl_der=crl(self.client,self.client_key,number=3)),
             replace(revoked,generation=4),replace(revoked,generation=1)]
        for c in bad:
            with self.assertRaises(Refused):validate(c,self.trust,second,NOW)
        third=replace(revoked,generation=3,client_crl_der=crl(self.client,self.client_key,number=3,serials=(7,9)))
        self.assertEqual(validate(third,self.trust,second,NOW).next_floor.revoked_serials,(7,9))

    def test_crl_signed_chronology_and_monotonic_issuance_floor(self):
        issued=NOW-timedelta(hours=1)
        first=self.initial().next_floor
        self.assertEqual(first.crl_issued_at,issued)
        self.assertNotIn(str(issued),repr(first))
        previous_issue=replace(self.good,generation=2,client_crl_der=crl(self.client,self.client_key,number=2,last=issued-timedelta(seconds=1)))
        with self.assertRaisesRegex(Refused,"^CRL_ISSUANCE_ROLLBACK$"):
            validate(previous_issue,self.trust,first,NOW)
        # CRL timestamps have one-second precision; a new signed number may
        # carry an amended inventory at the same second, not a reused number.
        same_second=replace(self.good,generation=2,allowed_serials=(8,),client_crl_der=crl(
            self.client,self.client_key,number=2,serials=(7,),last=issued,revocation_date=issued,
            invalidity_date=issued-timedelta(seconds=1)))
        second=validate(same_second,self.trust,first,NOW).next_floor
        self.assertEqual(second.crl_issued_at,issued);self.assertEqual(second.revoked_serials,(7,))
        changed_same_number=replace(same_second,generation=3,client_crl_der=crl(
            self.client,self.client_key,number=2,serials=(7,),last=issued+timedelta(seconds=1)))
        with self.assertRaisesRegex(Refused,"^CRL_CONFLICT$"):
            validate(changed_same_number,self.trust,second,NOW)
        # Revocation date must not postdate the signed CRL issue, even if it is
        # now in the past. InvalidityDate cannot postdate listed revocation.
        for der,code in ((crl(self.client,self.client_key,number=2,serials=(7,),last=issued,
                              revocation_date=issued+timedelta(seconds=1)),"CRL_ENTRY"),
                         (crl(self.client,self.client_key,number=2,serials=(7,),last=issued,
                              revocation_date=issued-timedelta(seconds=1),invalidity_date=issued),"CRL_ENTRY_EXTENSION")):
            with self.assertRaisesRegex(Refused,"^"+code+"$"):
                validate(replace(same_second,client_crl_der=der),self.trust,first,NOW)
        later=replace(same_second,generation=3,client_crl_der=crl(self.client,self.client_key,number=3,
                      serials=(7,),last=issued+timedelta(seconds=1)))
        self.assertEqual(validate(later,self.trust,second,NOW).next_floor.crl_issued_at,issued+timedelta(seconds=1))
        for malformed in (None,issued.replace(tzinfo=None),issued.replace(microsecond=1),NOW+timedelta(seconds=1)):
            with self.assertRaisesRegex(Refused,"^FLOOR$"):
                validate(self.good,self.trust,replace(first,crl_issued_at=malformed),NOW)
        with self.assertRaisesRegex(Refused,"^GENERATION_CONFLICT$"):
            validate(self.good,self.trust,replace(first,crl_issued_at=issued-timedelta(seconds=1)),NOW)

    def test_actual_parser_version_and_unsupported_general_name_redacted(self):
        raw=self.good.server_leaf_der
        marker=b"\xa0\x03\x02\x01\x02";self.assertEqual(raw.count(marker),1)
        wrong_version=raw.replace(marker,b"\xa0\x03\x02\x01\x03",1)
        # Unsupported x400Address GeneralName in a synthetic signed SAN.
        pub=self.leaf_key.public_key()
        unsupported=(x509.CertificateBuilder().subject_name(dn("synthetic malformed name"))
            .issuer_name(self.server.subject).public_key(pub).serial_number(123)
            .not_valid_before(NOW-timedelta(days=1)).not_valid_after(NOW+timedelta(days=7))
            .add_extension(x509.BasicConstraints(ca=False,path_length=None),critical=True)
            .add_extension(usage(False),critical=True)
            .add_extension(x509.UnrecognizedExtension(ExtensionOID.SUBJECT_ALTERNATIVE_NAME,b"\x30\x02\xa3\x00"),critical=False)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]),critical=False)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(pub),critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(self.server_key.public_key()),critical=False)
            .sign(self.server_key,hashes.SHA256()).public_bytes(DER))
        for der in (wrong_version,unsupported):
            with self.assertRaisesRegex(Refused,"^CERT_OR_CRL_INVALID$") as ex:
                validate(replace(self.good,server_leaf_der=der),self.trust,None,NOW,bootstrap_confirmed=True)
            self.assertTrue(ex.exception.__suppress_context__)
            self.assertNotIn(NAME,str(ex.exception));self.assertNotIn("synthetic malformed name",str(ex.exception))

    def test_unrevoked_device_removal_refused(self):
        floor=self.initial().next_floor
        with self.assertRaisesRegex(Refused,"DEVICE_REMOVAL_UNREVOKED"):
            validate(replace(self.good,generation=2,allowed_serials=(8,)),self.trust,floor,NOW)
        # Explicit additional device still only a proposed allowlist change,
        # not authorization or activation. No removals without revocation.
        added=validate(replace(self.good,generation=2,allowed_serials=(7,8)),self.trust,floor,NOW)
        self.assertEqual(added.allowlisted_count,2)

    def test_same_generation_conflicts_or_bad_floor(self):
        first=self.initial().next_floor
        for candidate,floor in ((replace(self.good,allowed_serials=(9,)),first),
            (self.good,replace(first,crl_number=True)),(self.good,replace(first,revoked_serials=(7,))),
            (self.good,replace(first,trust_sha256="a"*64)),(self.good,replace(first,bundle_sha256="private")),
            (self.good,replace(first,generation=0))):
            with self.assertRaises(Refused):validate(candidate,self.trust,floor,NOW)

    def test_wrong_name_wildcard_multi_san_wrong_chain_eku(self):
        for der in (
            leaf(self.leaf_key,self.server,self.server_key,sans=[x509.DNSName("other.synthetic.net")]),
            leaf(self.leaf_key,self.server,self.server_key,sans=[x509.DNSName("*.synthetic.net")]),
            leaf(self.leaf_key,self.server,self.server_key,sans=[x509.DNSName(NAME),x509.DNSName("other.synthetic.net")]),
            leaf(self.leaf_key,self.foreign,self.foreign_key),
            leaf(self.leaf_key,self.server,self.server_key,eku=[ExtendedKeyUsageOID.CLIENT_AUTH])):
            with self.assertRaises(Refused):validate(replace(self.good,server_leaf_der=der),self.trust,None,NOW,bootstrap_confirmed=True)

    def test_ordered_intermediate_chain_and_reject_unused_certificate(self):
        ikey=key();pub=ikey.public_key()
        intermediate=(x509.CertificateBuilder().subject_name(dn("synthetic intermediate"))
            .issuer_name(self.server.subject).public_key(pub).serial_number(101)
            .not_valid_before(NOW-timedelta(days=1)).not_valid_after(NOW+timedelta(days=30))
            .add_extension(x509.BasicConstraints(ca=True,path_length=0),critical=True)
            .add_extension(usage(True),critical=True)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(pub),critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(self.server_key.public_key()),critical=False)
            .sign(self.server_key,hashes.SHA256()))
        chain=(intermediate.public_bytes(DER),)
        candidate=replace(self.good,server_leaf_der=leaf(self.leaf_key,intermediate,ikey),
                          server_intermediates_der=chain)
        self.assertEqual(validate(candidate,self.trust,None,NOW,bootstrap_confirmed=True).status,"validated_candidate")
        for bad in (replace(candidate,server_intermediates_der=()),
                    replace(candidate,server_intermediates_der=chain+(self.foreign.public_bytes(DER),)),
                    replace(candidate,server_intermediates_der=(self.foreign.public_bytes(DER),)+chain)):
            with self.assertRaises(Refused):validate(bad,self.trust,None,NOW,bootstrap_confirmed=True)

    def test_expired_not_yet_valid_or_short_server_and_crl(self):
        for der in (leaf(self.leaf_key,self.server,self.server_key,remaining=timedelta(hours=1)),
                    leaf(self.leaf_key,self.server,self.server_key,remaining=timedelta(hours=-1)),
                    leaf(self.leaf_key,self.server,self.server_key,before=NOW+timedelta(minutes=1))):
            with self.assertRaises(Refused):validate(replace(self.good,server_leaf_der=der),self.trust,None,NOW,bootstrap_confirmed=True)
        for der in (crl(self.client,self.client_key,remaining=timedelta(hours=1)),
                    crl(self.client,self.client_key,remaining=timedelta(minutes=-1)),
                    crl(self.client,self.client_key,remaining=timedelta(days=32)),
                    crl(self.client,self.client_key,last=NOW+timedelta(seconds=1))):
            with self.assertRaises(Refused):validate(replace(self.good,client_crl_der=der),self.trust,None,NOW,bootstrap_confirmed=True)

    def test_wrong_ca_signature_delta_duplicate_and_remove_from_crl(self):
        for der in (crl(self.foreign,self.foreign_key),crl(self.client,self.foreign_key),
                    crl(self.client,self.client_key,delta=True),crl(self.client,self.client_key,serials=(10,10)),
                    crl(self.client,self.client_key,serials=(10,),reason=x509.ReasonFlags.remove_from_crl)):
            with self.assertRaises(Refused):validate(replace(self.good,client_crl_der=der),self.trust,None,NOW,bootstrap_confirmed=True)

    def test_invalid_inputs_bounds_and_no_echo(self):
        for c in (replace(self.good,generation=True),replace(self.good,allowed_serials=()),
                  replace(self.good,allowed_serials=(7,7)),replace(self.good,allowed_serials=(9,7)),
                  replace(self.good,allowed_serials=(True,)),replace(self.good,allowed_serials=tuple(range(1,18))),
                  replace(self.good,server_leaf_der=b"PRIVATE-"+b"x"*32768),
                  replace(self.good,client_crl_der=b"PRIVATE-"+b"x"*131072),
                  replace(self.good,server_intermediates_der=(self.good.server_leaf_der,)),
                  replace(self.good,client_crl_der=self.good.client_crl_der+b"PRIVATE")):
            with self.assertRaises(Refused) as ex:validate(c,self.trust,None,NOW,bootstrap_confirmed=True)
            self.assertNotIn("PRIVATE",str(ex.exception))
        for t in (replace(self.trust,fqdn="https://"+NAME),replace(self.trust,server_root_sha256="0"*64),
                  replace(self.trust,client_ca_der=self.trust.server_root_der,client_ca_sha256=self.trust.server_root_sha256)):
            with self.assertRaises(Refused):validate(self.good,t,None,NOW,bootstrap_confirmed=True)
        for now in (NOW.replace(tzinfo=None),NOW.replace(microsecond=1),"now"):
            with self.assertRaises(Refused):validate(self.good,self.trust,None,now,bootstrap_confirmed=True)


if __name__=="__main__":unittest.main()
