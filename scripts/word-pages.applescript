on run argv
    set inputFile to POSIX file (item 1 of argv)
    set documentName to item 2 of argv
    tell application id "com.microsoft.Word"
        open inputFile with read only without add to recent files
        set pageDocument to document documentName
        try
            set show hidden bookmarks of pageDocument to true
            repaginate pageDocument
            set output to ""
            repeat with marker in (get bookmarks of pageDocument)
                set markerName to name of marker
                if markerName starts with "fk_toc_" or markerName starts with "fk_row_" or markerName starts with "fk_layout_" or markerName starts with "_Toc" then
                    set markerRange to collapse range (text object of marker) direction collapse start
                    set pageNumber to get range information markerRange information type active end adjusted page number
                    set output to output & markerName & tab & pageNumber & linefeed
                end if
            end repeat
            close pageDocument saving no
            return output
        on error errMsg number errNum
            close pageDocument saving no
            error errMsg number errNum
        end try
    end tell
end run
