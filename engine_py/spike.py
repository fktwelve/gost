"""ZIP roundtrip with exact preservation of unpacked parts."""
from io import BytesIO
from zipfile import ZipFile


def roundtrip(source):
    result = BytesIO()
    with ZipFile(BytesIO(source)) as original:
        if original.testzip() is not None:
            raise ValueError("Invalid CRC")
        with ZipFile(result, "w") as output:
            for info in original.infolist():
                output.writestr(info, original.read(info))
    return result.getvalue()
