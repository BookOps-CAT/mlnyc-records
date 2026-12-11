"""Manage WorldCat Metadata API queries to retrieve data for set parts."""

from __future__ import annotations

import logging
import os
from types import TracebackType
from typing import Any, Self

from bookops_worldcat import MetadataSession, WorldcatAccessToken
from pymarc import Field, Record

logger = logging.getLogger(__name__)

FORMAT_MAPPING = {
    "dvd": "x4:DVD",
    "playaway": "x0:AudioBook AND kw:playaway",
    "lprint": "x4:LargePrint",
    "book": "x4:PrintBook",
    "game": "x0:Game",
}


class BriefBibResponse:
    """Brief response returned by WorldCat Metadata API."""

    def __init__(self, wc_response: dict[str, Any]) -> None:
        """Initialize BriefBibResponse instance with a json API response."""
        self.cat_level: str | None = wc_response.get("catalogingInfo", {}).get(
            "levelOfCataloging"
        )
        self.oclc_number = wc_response["oclcNumber"]

    def sort_key(self) -> tuple[int, int]:
        """Key to be used when sorting list of responses by cataloging level."""
        if self.cat_level in [" ", "I"]:
            return (0, 0)
        if self.cat_level is None:
            return (2, 0)
        if self.cat_level in ["K", "L", "M"]:
            return (1, 9)
        return (1, int(self.cat_level))


class FullWorldCatResponse:
    """Full MARC record response by WorldCat Metadata API."""

    def __init__(self, format: str | None, isbn: str, wc_response: Record) -> None:
        """Initialize a FullWorldCatResponse with an ISBN and pymarc Record object."""
        self.format = format
        self.isbn = isbn
        self.record = wc_response

        if self.isbn and not self.isbn.isnumeric():
            self.isbn = self.record.isbn

    @property
    def author_data(self) -> Field | None:
        """100/110/111 field from record, if present."""
        field = (
            self.record.get("100") or self.record.get("110") or self.record.get("111")
        )
        return field if field else None

    @property
    def author_name(self) -> str | None:
        """Author name from 100/110/111, if present."""
        if not self.author_data:
            return None
        return self.author_data["a"].rstrip(" ,")

    @property
    def author_dates(self) -> str | None:
        """Author dates from 100/110/111, if present."""
        if not self.author_data:
            return None
        return self.author_data.get("d", "").rstrip(",")

    @property
    def description(self) -> str:
        """Description of work from MARC 520, if present."""
        try:
            return self.record["520"].format_field()
        except KeyError:
            return ""

    @property
    def pub_date(self) -> str | None:
        """Publication date from 260/264, if present."""
        pub_date = self.record.pubyear
        if isinstance(pub_date, str) and "-" not in pub_date:
            return pub_date.strip("[].")
        elif isinstance(pub_date, str) and "-" in pub_date:
            return pub_date.strip(".")
        return pub_date

    @property
    def title(self) -> str:
        """Title of work with with $p."""
        title_field = self.record["245"]
        title = title_field["a"] + title_field.get("b", "")
        title_part = title_field.get("p")
        if title_part:
            title += f" {title_part}"
        return title.strip(" :/.")

    def to_dict(self) -> dict[str, Any]:
        """Export FullWorldCatResponse properties to a dictionary."""
        return {
            "author_name": self.author_name,
            "author_dates": self.author_dates,
            "description": self.description,
            "format": self.format,
            "isbn": self.isbn,
            "pub_date": self.pub_date,
            "title": self.title,
        }


class WorldcatManager:
    """Manage interactions with WorldCat Metadata API."""

    def __init__(self) -> None:
        """Initialize WorldcatManager with a token."""
        self.worldcat_token = WorldcatAccessToken(
            key=os.environ["WORLDCAT_KEY"],
            secret=os.environ["WORLDCAT_SECRET"],
            scopes="WorldCatMetadataAPI",
        )
        self.session: MetadataSession

    def __enter__(self) -> Self:
        """Open WorldcatManager as a context manager."""
        self.session = MetadataSession(
            authorization=self.worldcat_token, timeout=(10, 10), totalRetries=2
        )
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        """Close WorldcatManager context manager."""
        self.session.close()

    def _parse_title(self, title: str | None = None) -> str | None:
        if title:
            title = title.split("by")[0].strip(", ")
        return title

    def search_brief_bibs(
        self, format: str | None, isbn: str, title: str | None = None
    ) -> list[dict[str, Any]]:
        """Search Worldcat based on a unique identifier, format, and title."""
        logger.debug(f"ISBN/UPC `{isbn}`: searching brief bib records.")
        format_attrs = FORMAT_MAPPING.get(format)
        if format_attrs:
            query = f"sn:{isbn} AND {format_attrs}"
            title_query = f"ti:{title} AND {format_attrs}" if title else None
        else:
            query = f"sn:{isbn}"
            title_query = f"ti:{title}" if title else None
        brief_bib = self.session.brief_bibs_search(q=query)
        brief_bib_json = brief_bib.json()
        brief_records = brief_bib_json.get("briefRecords", [])
        if not brief_records:
            logger.debug(f"{len(brief_records)} records found for `{query}`.")
        if brief_records or not title_query:
            return brief_records
        logger.debug(f"Title `{title}`: searching brief bib records.")
        brief_bib = self.session.brief_bibs_search(q=title_query)
        brief_bib_json = brief_bib.json()
        return brief_bib_json.get("briefRecords", [])

    def get_oclcs_from_brief_bibs(self, brief_bibs: list[dict[str, Any]]) -> list[str]:
        """Parse brief bib response and sort based on level of cataloging."""
        if not brief_bibs:
            return []
        responses = [BriefBibResponse(i) for i in brief_bibs]
        sorted_responses = sorted(responses, key=BriefBibResponse.sort_key)
        return [i.oclc_number for i in sorted_responses]

    def get_worldcat_data_for_part(
        self, isbn: str, format: str | None = "book", title: str | None = None
    ) -> dict[str, Any]:
        """Search Worldcat for records for a component part of a Teacher set."""
        brief_bibs = self.search_brief_bibs(isbn=isbn, format=format, title=title)
        oclc_numbers = self.get_oclcs_from_brief_bibs(brief_bibs=brief_bibs)
        if not oclc_numbers:
            logger.info(
                f"No records found in WorldCat for `sn:{isbn}`, "
                f"`ti:{title}` and `{format}`."
            )
            return {"title": title, "format": format, "isbn": isbn}
        parsed_title = self._parse_title(title)
        skipped_recs = []
        for oclc in oclc_numbers:
            logger.debug(f"OCLC number `{oclc}`: retrieving full bib record.")
            full_bib = self.session.bib_get(oclc, responseFormat="application/marc")
            full_rec = FullWorldCatResponse(
                isbn=isbn, format=format, wc_response=Record(data=full_bib.content)
            )
            if not full_rec.description or (
                parsed_title
                and parsed_title.casefold() not in full_rec.title.casefold()
            ):
                logger.info(
                    f"Full bib record for `{oclc}` missing description "
                    f"or title match. Checking next record if present."
                )
                skipped_recs.append(full_rec)
                continue
            else:
                return full_rec.to_dict()
        return skipped_recs[0].to_dict()
