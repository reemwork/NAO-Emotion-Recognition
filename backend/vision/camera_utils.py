
# Responsible: Reem
# This file checks the images we receive and saves them.

from io import BytesIO
from pathlib import Path

from fastapi import HTTPException, UploadFile
from PIL import Image

# limit the image size to 10 MB
MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_IMAGE_PIXELS = 20_000_000


async def read_image(frame: UploadFile) -> Image.Image:
    # read the image and make sure its valid
    data = await frame.read(MAX_IMAGE_BYTES + 1)

    # reject empty or too large images
    if not data or len(data) > MAX_IMAGE_BYTES:
        raise HTTPException(
            status_code=400,
            detail="Image must be non-empty and at most 10 MB."
        )

    try:
        with Image.open(BytesIO(data)) as uploaded:
            if uploaded.width * uploaded.height > MAX_IMAGE_PIXELS:
                raise ValueError("Image dimensions are too large.")

            # convert the image to rgb before processing it
            image = uploaded.convert("RGB")
            image.load()
            return image

    except (OSError, ValueError, Image.DecompressionBombError) as error:
        raise HTTPException(
            status_code=400,
            detail="Invalid image file."
        ) from error


def save_image(
    image: Image.Image,
    folder: Path,
    filename: str,
    root: Path
) -> str:
    # save the image as jpg and return its path
    # create the folder if it doesnt exist
    folder.mkdir(parents=True, exist_ok=True)

    path = folder / filename
    image.save(path, format="JPEG", quality=90)

    return path.relative_to(root).as_posix()
