"""Enveloped XMLDSig signer adapter for SUNAT UBL 2.1 documents."""

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.serialization import pkcs12
from lxml import etree
from signxml import methods
from signxml.signer import XMLSigner

from solia.application.ports.sunat import SignedXmlResult

_DS_NS = "http://www.w3.org/2000/09/xmldsig#"
_C14N_1_0 = "http://www.w3.org/TR/2001/REC-xml-c14n-20010315"


class SignXmlSigner:
    """Sign UBL 2.1 XML documents using enveloped XMLDSig for SUNAT."""

    def sign(self, xml_str: str, pfx_bytes: bytes, pfx_password: str) -> SignedXmlResult:
        """Load PKCS#12 credentials, sign XML in-place at the ds:Signature placeholder."""
        private_key, certificate, _additional_certs = pkcs12.load_key_and_certificates(
            pfx_bytes,
            pfx_password.encode("utf-8"),
        )
        if private_key is None or certificate is None:
            raise ValueError("PFX bundle must contain both a private key and an X.509 certificate.")

        key_pem = private_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
        cert_pem = certificate.public_bytes(encoding=serialization.Encoding.PEM).decode("ascii")

        parser = etree.XMLParser(remove_blank_text=False)
        root = etree.fromstring(xml_str.encode("ISO-8859-1"), parser=parser)

        signer = XMLSigner(
            method=methods.enveloped,
            signature_algorithm="rsa-sha256",
            digest_algorithm="sha256",
            c14n_algorithm=_C14N_1_0,
        )
        signed_root = signer.sign(
            root,
            key=key_pem,
            cert=cert_pem,
        )

        signature_el = signed_root.find(f".//{{{_DS_NS}}}Signature")
        if signature_el is None:
            raise RuntimeError("Signed XML does not contain a ds:Signature element.")
        signature_el.set("Id", "SignSUNAT")

        digest_el = signature_el.find(f".//{{{_DS_NS}}}DigestValue")
        if digest_el is None or not digest_el.text:
            raise RuntimeError("Signed XML does not contain a ds:DigestValue element.")
        digest_value = digest_el.text.strip()

        xml_bytes: bytes = etree.tostring(
            signed_root,
            encoding="ISO-8859-1",
            xml_declaration=True,
            pretty_print=False,
        )
        return SignedXmlResult(xml_bytes=xml_bytes, digest_value=digest_value)
