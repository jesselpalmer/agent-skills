from accounts import create, visit
from greeting import greet


def onboard(store, name):
    account = create(store, name)
    visit(store, account)
    return greet(store, name)
