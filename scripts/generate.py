
import gzip
import os
import re
import copy
import urllib.request
import xml.etree.ElementTree as ET
from urllib.parse import urlparse


def is_tsepg_source(url):
    return urlparse(url).hostname == "tsepg.code9.workers.dev"


def normalize_tsepg_ids(root):
    """
    Convert TSEPG channel IDs to ts<number>.
    Update both channel IDs and programme channel references.
    """
    id_mapping = {}
    used_numbers = set()
    next_number = 1

    def get_ts_id(original_id):
        nonlocal next_number

        if original_id in id_mapping:
            return id_mapping[original_id]

        # Preserve an existing ts<number> ID.
        match = re.fullmatch(r"ts(\d+)", original_id)

        if match:
            number = int(match.group(1))
        else:
            # Extract the numeric portion of the original ID.
            numbers = re.findall(r"\d+", original_id)

            if numbers:
                number = int(numbers[-1])
            else:
                number = next_number

            # Avoid collisions between different original IDs.
            while number in used_numbers:
                number = max(next_number, number + 1)

        used_numbers.add(number)
        next_number = max(next_number, number + 1)

        new_id = f"ts{number}"
        id_mapping[original_id] = new_id

        return new_id

    # First update channel definitions.
    for channel in root.iter("channel"):
        original_id = channel.get("id")

        if original_id:
            channel.set("id", get_ts_id(original_id))

    # Then update programme references.
    for programme in root.iter("programme"):
        original_id = programme.get("channel")

        if original_id:
            programme.set("channel", get_ts_id(original_id))

    print("TSEPG channel IDs normalized to ts<number>.")


def generate_merged_epg():

    sources_env = os.environ.get("EPG_SOURCES", "")

    sources = [
        s.strip()
        for s in sources_env.replace(",", "\n").splitlines()
        if s.strip()
    ]

    if not sources:
        raise RuntimeError("No EPG sources found in EPG_SOURCES secret.")

    root_dir = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..")
    )

    output_path = os.path.join(root_dir, "AIO_epg.xml.gz")

    combined_root = ET.Element("tv")

    channel_ids = set()

    total_channels = 0
    total_programmes = 0
    successful_sources = 0

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        )
    }

    for idx, source in enumerate(sources):

        print(f"\n--- Processing Source #{idx + 1}: {source} ---")

        temp_file = os.path.join(
            root_dir, f"temp_{idx}.xml.gz"
        )

        try:
            req = urllib.request.Request(
                source,
                headers=headers
            )

            with urllib.request.urlopen(req, timeout=180) as response:
                with open(temp_file, "wb") as out_file:
                    out_file.write(response.read())

            with gzip.open(temp_file, "rb") as f_in:
                tree = ET.parse(f_in)
                root = tree.getroot()

            # Apply special ID transformation only to TSEPG.
            if is_tsepg_source(source):
                normalize_tsepg_ids(root)

            source_channels = 0
            source_programmes = 0

            for elem in root.iter():

                if elem.tag == "channel":

                    ch_id = elem.get("id")

                    if ch_id and ch_id not in channel_ids:
                        channel_ids.add(ch_id)

                        combined_root.append(
                            copy.deepcopy(elem)
                        )

                        source_channels += 1
                        total_channels += 1

                elif elem.tag == "programme":

                    combined_root.append(
                        copy.deepcopy(elem)
                    )

                    source_programmes += 1
                    total_programmes += 1

            successful_sources += 1

            print(
                f"Extracted {source_channels} channels "
                f"and {source_programmes} programmes."
            )

        except Exception as e:

            print(
                f"Error processing source #{idx + 1}: {e}"
            )

        finally:

            if os.path.exists(temp_file):
                os.remove(temp_file)

    print("\n========== EPG SUMMARY ==========")
    print(f"Successful sources: {successful_sources}/{len(sources)}")
    print(f"Total channels: {total_channels}")
    print(f"Total programmes: {total_programmes}")

    # Do not overwrite an existing valid EPG if every source fails.
    if successful_sources == 0:
        raise RuntimeError("All EPG sources failed. Output not updated.")

    print(f"\nWriting compressed EPG to {output_path}")

    combined_tree = ET.ElementTree(combined_root)

    with gzip.open(output_path, "wb") as f_out:
        combined_tree.write(
            f_out,
            encoding="utf-8",
            xml_declaration=True
        )

    print("EPG generation completed successfully!")


if __name__ == "__main__":
    generate_merged_epg()
