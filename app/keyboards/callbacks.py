from aiogram.filters.callback_data import CallbackData


class MenuCb(CallbackData, prefix="menu"):
    """action: main | create | waiting | published | groups | select | help | categories | admins | channel"""
    action: str


class CategoryCb(CallbackData, prefix="cat"):
    """flow: ad (creating a post) | flt (a filter)"""
    flow: str
    category_id: int


class PageCb(CallbackData, prefix="page"):
    """target: ad_cat | flt_cat | own_cat"""
    target: str
    page: int


class TagCb(CallbackData, prefix="tag"):
    flow: str
    tag_id: int
    page: int


class StepCb(CallbackData, prefix="step"):
    """A button that moves a dialog on (see the handlers for the list of steps)."""
    step: str


class DaysCb(CallbackData, prefix="days"):
    """Display period of a post."""
    days: int


class TimeCb(CallbackData, prefix="time"):
    """Move the chosen publication time by this many minutes."""
    minutes: int


class WaitCb(CallbackData, prefix="wait"):
    """A post waiting for publication. action: page | time | now | del | del_ok"""
    action: str
    ad_id: int = 0
    page: int = 0


class MyAdCb(CallbackData, prefix="myad"):
    """Published posts. action: page | stop | stop_ok"""
    action: str
    ad_id: int = 0
    page: int = 0


class GroupCb(CallbackData, prefix="grp"):
    """action: page | toggle | card | unlink | unlink_ok | refresh | auto"""
    action: str
    group_id: int = 0
    page: int = 0


class FilterCb(CallbackData, prefix="flt"):
    """action: show | edit | reset (use the common filter). group_id 0 is the common filter."""
    action: str
    group_id: int = 0


class SelCb(CallbackData, prefix="sel"):
    """Choosing groups for a selection. action: toggle | page | next | by_filters | new"""
    action: str
    group_id: int = 0
    page: int = 0


class AdminCb(CallbackData, prefix="adm"):
    """action: add | del | transfer | transfer_ok (user_id is the new owner)"""
    action: str
    user_id: int = 0


class ChannelCb(CallbackData, prefix="chan"):
    """action: change"""
    action: str


class OwnerCatCb(CallbackData, prefix="ocat"):
    """action: toggle | add"""
    action: str
    category_id: int = 0
    page: int = 0
