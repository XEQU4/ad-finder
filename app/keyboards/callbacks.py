from aiogram.filters.callback_data import CallbackData


class MenuCb(CallbackData, prefix="menu"):
    """action: main | create | my_ads | group | filter | categories | help"""
    action: str


class CategoryCb(CallbackData, prefix="cat"):
    """flow: ad (creating a post) | flt (filtering)"""
    flow: str
    category_id: int


class PageCb(CallbackData, prefix="page"):
    """target: ad_cat | flt_cat | ad_tags | flt_tags | own_cat"""
    target: str
    page: int


class TagCb(CallbackData, prefix="tag"):
    flow: str
    tag_id: int
    page: int


class StepCb(CallbackData, prefix="step"):
    """A button that moves a dialog on (see the handlers for the list of steps)."""
    step: str


class MyAdCb(CallbackData, prefix="myad"):
    """action: cancel (a waiting post) | stop (an active post)"""
    action: str
    ad_id: int


class OwnerCatCb(CallbackData, prefix="ocat"):
    """action: toggle | add"""
    action: str
    category_id: int = 0
    page: int = 0


class GroupCb(CallbackData, prefix="grp"):
    """action: unlink"""
    action: str
