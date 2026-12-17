"""Carry only supported equatorial FITS transforms, never observation metadata."""

from math import isfinite

AXES = ("RA---TAN", "DEC--TAN")
BASE = ("CRPIX1", "CRPIX2", "CRVAL1", "CRVAL2")
CD = ("CD1_1", "CD1_2", "CD2_1", "CD2_2")
PC = ("PC1_1", "PC1_2", "PC2_1", "PC2_2")


def sky_header(header):
    """Return a bounded, numeric transform or no solution. No implicit pixel scale."""
    try:
        axes = (header.get("CTYPE1"), header.get("CTYPE2"))
        sip = axes == ("RA---TAN-SIP", "DEC--TAN-SIP")
        if not sip and axes != AXES:
            return {}
        if any(str(header.get(f"CUNIT{i}", "deg")).lower() != "deg" for i in (1, 2)):
            return {}
        if (
            header.get("RADESYS", "ICRS") not in ("ICRS", "FK5")
            or header.get("EQUINOX", 2000) != 2000
        ):
            return {}
        if any(
            k in header
            for k in ("CROTA1", "CROTA2", "CPDIS1", "CPDIS2", "D2IMDIS1", "D2IMDIS2")
        ):
            return {}
        if any(k in header for k in CD):
            if any(k in header for k in PC):
                return {}
            # CD off-diagonal entries may be omitted for axis-aligned images.
            if not (
                ("CD1_1" in header and "CD2_2" in header)
                or ("CD1_2" in header and "CD2_1" in header)
            ):
                return {}
            values = {key: header.get(key, 0.0) for key in CD}
        else:
            values = {key: header[key] for key in ("CDELT1", "CDELT2")}
            values.update({key: header[key] for key in PC if key in header})
        values.update({key: header[key] for key in BASE})
        if not -90 <= values["CRVAL2"] <= 90:
            return {}
        for key in ("LONPOLE", "LATPOLE", "EQUINOX"):
            if key in header:
                values[key] = header[key]
        for prefix in ("A", "B", "AP", "BP"):
            name = prefix + "_ORDER"
            if name not in header:
                if sip and prefix in ("A", "B"):
                    return {}
                continue
            order = header[name]
            if not sip or type(order) is not int or not 1 <= order <= 9:
                return {}
            values[name] = order
            for i in range(order + 1):
                for j in range(order + 1 - i):
                    key = f"{prefix}_{i}_{j}"
                    if key in header:
                        values[key] = header[key]
        if not all(type(v) in (float, int) and isfinite(v) for v in values.values()):
            return {}
        return dict(
            values,
            CTYPE1=axes[0],
            CTYPE2=axes[1],
            RADESYS=header.get("RADESYS", "ICRS"),
        )
    except (ValueError, TypeError, KeyError, OverflowError):
        return {}
