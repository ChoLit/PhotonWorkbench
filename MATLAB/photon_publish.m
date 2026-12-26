function name=photon_publish(data,request)
% Never overwrite objects in the user's base workspace.
assert(isvarname(request),'无效变量名')
name=matlab.lang.makeUniqueStrings(char(request),evalin('base','who'),namelengthmax);
assignin('base',name,data)
end