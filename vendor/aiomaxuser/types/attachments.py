from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from ..enums import AttachmentType
from ..transport.protocol import Int64
from ._utils import as_dict, as_int, as_list, as_optional_int, as_optional_str, as_str


@dataclass
class Attachment:
    type: AttachmentType
    raw: Dict[str, Any] = field(default_factory=dict, repr=False)

    def to_request(self) -> Optional[Dict[str, Any]]:
        return None

    @staticmethod
    def parse(data: Any) -> "Attachment":
        data = as_dict(data)
        attachment_type = AttachmentType(as_str(data.get("_type")).upper())
        parser = _PARSERS.get(attachment_type)
        if parser is None:
            return Attachment(type=attachment_type, raw=data)
        return parser(data)


@dataclass
class PhotoAttachment(Attachment):
    photo_id: int = 0
    token: str = ""
    base_url: str = ""
    width: Optional[int] = None
    height: Optional[int] = None
    preview_data: Optional[str] = None

    @property
    def url(self) -> str:
        return f"{self.base_url}&sig={self.token}" if self.base_url and self.token else self.base_url

    def to_request(self) -> Dict[str, Any]:
        return {"_type": "PHOTO", "photoToken": self.token}

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "PhotoAttachment":
        return cls(
            type=AttachmentType.PHOTO,
            raw=data,
            photo_id=as_int(data.get("photoId")),
            token=as_str(data.get("photoToken")),
            base_url=as_str(data.get("baseUrl")),
            width=as_optional_int(data.get("width")),
            height=as_optional_int(data.get("height")),
            preview_data=as_optional_str(data.get("previewData")),
        )


@dataclass
class VideoAttachment(Attachment):
    video_id: int = 0
    token: str = ""
    duration: Optional[int] = None
    width: Optional[int] = None
    height: Optional[int] = None
    thumbnail: Optional[str] = None
    preview_data: Optional[str] = None

    def to_request(self) -> Dict[str, Any]:
        return {"_type": "VIDEO", "token": self.token, "videoId": Int64(self.video_id)}

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "VideoAttachment":
        return cls(
            type=AttachmentType.VIDEO,
            raw=data,
            video_id=as_int(data.get("videoId")),
            token=as_str(data.get("token")),
            duration=as_optional_int(data.get("duration")),
            width=as_optional_int(data.get("width")),
            height=as_optional_int(data.get("height")),
            thumbnail=as_optional_str(data.get("thumbnail")),
            preview_data=as_optional_str(data.get("previewData")),
        )


@dataclass
class FileAttachment(Attachment):
    file_id: int = 0
    name: str = ""
    size: Optional[int] = None
    token: str = ""

    def to_request(self) -> Dict[str, Any]:
        return {"_type": "FILE", "fileId": Int64(self.file_id)}

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "FileAttachment":
        return cls(
            type=AttachmentType.FILE,
            raw=data,
            file_id=as_int(data.get("fileId")),
            name=as_str(data.get("name")),
            size=as_optional_int(data.get("size")),
            token=as_str(data.get("token")),
        )


@dataclass
class AudioAttachment(Attachment):
    audio_id: int = 0
    url: str = ""
    token: str = ""
    duration: Optional[int] = None
    transcription_status: Optional[str] = None

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AudioAttachment":
        return cls(
            type=AttachmentType.AUDIO,
            raw=data,
            audio_id=as_int(data.get("audioId")),
            url=as_str(data.get("url")),
            token=as_str(data.get("token")),
            duration=as_optional_int(data.get("duration")),
            transcription_status=as_optional_str(data.get("transcriptionStatus")),
        )


@dataclass
class StickerAttachment(Attachment):
    sticker_id: int = 0
    url: str = ""
    width: Optional[int] = None
    height: Optional[int] = None

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "StickerAttachment":
        return cls(
            type=AttachmentType.STICKER,
            raw=data,
            sticker_id=as_int(data.get("stickerId")),
            url=as_str(data.get("url")),
            width=as_optional_int(data.get("width")),
            height=as_optional_int(data.get("height")),
        )


@dataclass
class ControlAttachment(Attachment):
    event: str = ""
    user_id: Optional[int] = None
    user_ids: List[int] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ControlAttachment":
        return cls(
            type=AttachmentType.CONTROL,
            raw=data,
            event=as_str(data.get("event")),
            user_id=as_optional_int(data.get("userId")),
            user_ids=[as_int(user_id) for user_id in as_list(data.get("userIds"))],
        )


_PARSERS = {
    AttachmentType.PHOTO: PhotoAttachment.from_dict,
    AttachmentType.VIDEO: VideoAttachment.from_dict,
    AttachmentType.FILE: FileAttachment.from_dict,
    AttachmentType.AUDIO: AudioAttachment.from_dict,
    AttachmentType.STICKER: StickerAttachment.from_dict,
    AttachmentType.CONTROL: ControlAttachment.from_dict,
}
