import SwiftUI

/// SwiftUI's `State` property wrapper aliased to avoid Command Line Tools macro resolution issues.
public typealias ViewState<Value> = SwiftUI.State<Value>
