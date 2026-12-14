"""Run using the Python interpreter providing LibreOffice's UNO bridge.
Never save the loaded document; only return actual layout measurements."""
import json, sys, time
import uno
from com.sun.star.beans import PropertyValue
from com.sun.star.connection import NoConnectException

def prop(name,value):
    p=PropertyValue(); p.Name=name; p.Value=value; return p

def main():
    path, connection = sys.argv[1:3]
    if "," not in connection: connection = "pipe,name=" + connection
    ctx=uno.getComponentContext()
    resolver=ctx.ServiceManager.createInstanceWithContext('com.sun.star.bridge.UnoUrlResolver',ctx)
    for _ in range(120):
        try:
            remote=resolver.resolve('uno:'+connection+';urp;StarOffice.ComponentContext'); break
        except NoConnectException: time.sleep(.1)
    else: raise RuntimeError('LibreOffice UNO unavailable')
    desktop=remote.ServiceManager.createInstanceWithContext('com.sun.star.frame.Desktop',remote)
    doc=desktop.loadComponentFromURL(uno.systemPathToFileUrl(path),'_blank',0,(
        prop('Hidden',True),prop('ReadOnly',True),prop('UpdateDocMode',0),prop('MacroExecutionMode',0)))
    if doc is None: raise RuntimeError('Cannot open document')
    try:
        view=doc.getCurrentController().getViewCursor(); view.jumpToLastPage(); total=view.getPage()
        pages={}; positions={}
        bookmarks=doc.getBookmarks()
        for name in bookmarks.getElementNames():
            if name.startswith(('fk_toc_', 'fk_row_', 'fk_layout_', '_Toc')):
                anchor=bookmarks.getByName(name).getAnchor()
                view.gotoRange(anchor.getStart(),False)
                pages[name]=str(view.getPage()); positions[name]=int(view.getPosition().Y)
        print(json.dumps({'pages':pages,'positions':positions,'total_pages':total}))
    finally: doc.close(True)

if __name__=='__main__': main()
